import Foundation
import Vision
import ImageIO

// Vision coordinates use the lower left corner; the UI converts them on drawing.
struct Box {
    let rect: CGRect
    let confidence: Float
}
struct Reference: Codable {
    let name: String
    let source: String
    let feature: Data
}
struct Gallery: Codable {
    let revision: Int
    let maximumDistance: Float
    let maximumRatio: Float
    let references: [Reference]
}
struct Sample {
    let name: String
    let source: String
    let feature: VNFeaturePrintObservation
}

func loadImage(_ path: String) -> CGImage? {
    guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
    // Apply EXIF orientation, including cellphone photos.
    return CGImageSourceCreateThumbnailAtIndex(source, 0, [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: 1920
    ] as CFDictionary)
}
func feature(_ image: CGImage) throws -> VNFeaturePrintObservation {
    let request = VNGenerateImageFeaturePrintRequest()
    request.revision = VNGenerateImageFeaturePrintRequestRevision2
    request.imageCropAndScaleOption = .scaleFit
    try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
    guard let result = request.results?.first else { throw NSError(domain: "CatFeature", code: 1) }
    return result
}
func distance(_ a: VNFeaturePrintObservation, _ b: VNFeaturePrintObservation) -> Float {
    var value: Float = 100
    do { try a.computeDistance(&value, to: b) } catch { return 100 }
    return value
}
func scores(_ query: VNFeaturePrintObservation, _ samples: [Sample], excluding: Int? = nil) -> [(String, Float)] {
    var byName: [String: [Float]] = [:]
    for (index, sample) in samples.enumerated() where index != excluding {
        byName[sample.name, default: []].append(distance(query, sample.feature))
    }
    return byName.map { name, values in
        let closest = values.sorted().prefix(2)
        return (name, closest.reduce(0, +) / Float(closest.count))
    }.sorted { $0.1 < $1.1 }
}
func emit(_ value: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]),
       let line = String(data: data, encoding: .utf8) { print(line); fflush(stdout) }
}
func prepare(_ root: String, _ output: String) throws {
    var samples: [Sample] = []
    var references: [Reference] = []
    for (folder, name) in [("Pheobe", "Phoebe"), ("Kobe", "Kobe"), ("María elsa", "María elsa")] {
        let directory = URL(fileURLWithPath: root).appendingPathComponent(folder)
        for url in try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil).sorted(by: { $0.path < $1.path }) {
            guard ["jpg", "jpeg", "png", "heic"].contains(url.pathExtension.lowercased()), let image = loadImage(url.path) else { continue }
            let print = try feature(image)
            let archive = try NSKeyedArchiver.archivedData(withRootObject: print, requiringSecureCoding: true)
            samples.append(Sample(name: name, source: url.path, feature: print))
            references.append(Reference(name: name, source: url.path, feature: archive))
        }
    }
    guard Set(samples.map { $0.name }).count == 3 else { throw NSError(domain: "MissingCatPhotos", code: 1) }
    // Tune rejection against other registered cats. This is not independent validation.
    let mistakes = samples.enumerated().compactMap { index, item -> Float? in
        let ranked = scores(item.feature, samples, excluding: index)
        guard ranked.count > 1, ranked[0].0 != item.name, ranked[0].1 <= ranked[1].1 * 0.90 else { return nil }
        return ranked[0].1
    }
    let limit = min(0.65, (mistakes.min() ?? 0.75) * 0.95)
    let gallery = Gallery(revision: 2, maximumDistance: limit, maximumRatio: 0.90, references: references)
    try JSONEncoder().encode(gallery).write(to: URL(fileURLWithPath: output), options: .atomic)
    let diagnostics = samples.enumerated().map { index, item -> [String: Any] in
        let ranked = scores(item.feature, samples, excluding: index)
        let accepted = ranked.count > 1 && ranked[0].1 <= limit && ranked[0].1 <= ranked[1].1 * gallery.maximumRatio
        return ["source": item.source, "expected": item.name, "prediction": accepted ? ranked[0].0 : "no reconocido", "scores": ranked.map { ["name": $0.0, "distance": $0.1] }]
    }
    emit(["references": references.count, "maximumDistance": limit, "leaveOneOut": diagnostics])
}
func findCats(_ image: CGImage) throws -> [Box] {
    var found: [Box] = []
    // Overlapping windows also find small cats and avoid splitting them at tile edges.
    var regions = [CGRect(x: 0, y: 0, width: 1, height: 1)]
    for y in [0.0, 0.4] { for x in [0.0, 0.4] { regions.append(CGRect(x: x, y: y, width: 0.6, height: 0.6)) } }
    for y in [0.0, 0.25, 0.5] { for x in [0.0, 0.25, 0.5] { regions.append(CGRect(x: x, y: y, width: 0.5, height: 0.5)) } }
    for region in regions {
        let pixel = CGRect(x: region.minX * Double(image.width), y: (1-region.maxY) * Double(image.height), width: region.width * Double(image.width), height: region.height * Double(image.height)).integral
        guard let tile = image.cropping(to: pixel) else { continue }
        let request = VNRecognizeAnimalsRequest()
        try VNImageRequestHandler(cgImage: tile, options: [:]).perform([request])
        for animal in request.results ?? [] {
            guard let cat = animal.labels.first(where: { $0.identifier.lowercased() == "cat" }), cat.confidence >= 0.45 else { continue }
            let b = animal.boundingBox
            let box = CGRect(x: region.minX + b.minX * region.width, y: region.minY + b.minY * region.height, width: b.width * region.width, height: b.height * region.height)
            found.append(Box(rect: box, confidence: cat.confidence))
        }
    }
    var unique: [Box] = []
    for item in found.sorted(by: { $0.confidence > $1.confidence }) {
        if !unique.contains(where: { other in
            let intersection = item.rect.intersection(other.rect)
            return !intersection.isNull && intersection.width * intersection.height / max(0.000001, min(item.rect.width * item.rect.height, other.rect.width * other.rect.height)) > 0.45
        }) { unique.append(item) }
    }
    return unique
}
func identify(_ image: CGImage, _ samples: [Sample], _ gallery: Gallery) throws -> [String: Any] {
    let query = try feature(image)
    let ranked = scores(query, samples)
    guard ranked.count >= 2 else { return ["name": "no reconocido"] }
    let accepted = ranked[0].1 <= gallery.maximumDistance && ranked[0].1 <= ranked[1].1 * gallery.maximumRatio
    return ["name": accepted ? ranked[0].0 : "no reconocido", "distance": ranked[0].1, "runnerUpDistance": ranked[1].1]
}
func analyse(_ image: CGImage, _ samples: [Sample], _ gallery: Gallery) throws -> [String: Any] {
    let start = Date()
    let boxes = try findCats(image)
    let detections = boxes.map { box -> [String: Any] in
        let b = box.rect
        let padded = b.insetBy(dx: -b.width * 0.12, dy: -b.height * 0.12).intersection(CGRect(x: 0, y: 0, width: 1, height: 1))
        let pixel = CGRect(x: padded.minX * Double(image.width), y: (1-padded.maxY) * Double(image.height), width: padded.width * Double(image.width), height: padded.height * Double(image.height)).integral
        var item: [String: Any] = ["x": b.minX, "y": b.minY, "w": b.width, "h": b.height, "confidence": box.confidence, "name": "no reconocido"]
        if min(pixel.width, pixel.height) >= 40, let crop = image.cropping(to: pixel), let result = try? identify(crop, samples, gallery) {
            item.merge(result) { _, new in new }
        }
        return item
    }
    return ["detections": detections, "milliseconds": Date().timeIntervalSince(start) * 1000]
}
func readExactly(_ size: Int) -> Data? {
    var data = Data()
    while data.count < size {
        guard let chunk = try? FileHandle.standardInput.read(upToCount: size-data.count), !chunk.isEmpty else { return nil }
        data.append(chunk)
    }
    return data
}

do {
    let args = CommandLine.arguments
    if args.count == 4 && args[1] == "--prepare" {
        try prepare(args[2], args[3])
    } else {
        guard args.count >= 2 else { throw NSError(domain: "Usage", code: 1) }
        let gallery = try JSONDecoder().decode(Gallery.self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))
        guard gallery.revision == 2 else { throw NSError(domain: "ModelRevision", code: 1) }
        let samples = try gallery.references.map { reference -> Sample in
            guard let observation = try NSKeyedUnarchiver.unarchivedObject(ofClass: VNFeaturePrintObservation.self, from: reference.feature) else { throw NSError(domain: "InvalidFeature", code: 1) }
            return Sample(name: reference.name, source: reference.source, feature: observation)
        }
        if args.count == 3 && ["--files", "--classify"].contains(args[2]) {
            while let path = readLine() {
                autoreleasepool {
                    do {
                        guard let image = loadImage(path) else { throw NSError(domain: "Image", code: 1) }
                        var result = try args[2] == "--classify" ? identify(image, samples, gallery) : analyse(image, samples, gallery)
                        result["source"] = path
                        emit(result)
                    } catch { emit(["error": "image_analysis", "source": path]) }
                }
            }
        } else {
            while let header = readExactly(4) {
                let encoded = header.reduce(0) { ($0 << 8) | Int($1) }
                let classifyOnly = encoded & 0x80000000 != 0
                let size = encoded & 0x7fffffff
                guard size > 0, size < 20_000_000, let data = readExactly(size) else { break }
                autoreleasepool {
                    do {
                        guard let source = CGImageSourceCreateWithData(data as CFData, nil), let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { throw NSError(domain: "Image", code: 1) }
                        emit(try classifyOnly || (args.count == 3 && args[2] == "--recognize") ? identify(image, samples, gallery) : analyse(image, samples, gallery))
                    } catch { emit(["error": "image_analysis"]) }
                }
            }
        }
    }
} catch {
    emit(["error": "detector_initialization", "detail": String(describing: error)])
    exit(1)
}
