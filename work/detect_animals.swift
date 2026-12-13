import Foundation
import Vision
import ImageIO

func detections(_ image: CGImage, x: Double, y: Double, scale: Double) -> [[String: Double]] {
    let request = VNRecognizeAnimalsRequest()
    do { try VNImageRequestHandler(cgImage: image, options: [:]).perform([request]) } catch { return [] }
    return (request.results ?? []).compactMap { animal in
        guard let label = animal.labels.first(where: { $0.identifier.lowercased() == "cat" }), label.confidence >= 0.3 else { return nil }
        let b = animal.boundingBox
        return ["x": x + b.minX * scale, "y": y + b.minY * scale, "w": b.width * scale, "h": b.height * scale, "confidence": Double(label.confidence)]
    }
}
func overlap(_ a: [String: Double], _ b: [String: Double]) -> Double {
    let left = max(a["x"]!, b["x"]!), bottom = max(a["y"]!, b["y"]!)
    let right = min(a["x"]! + a["w"]!, b["x"]! + b["w"]!), top = min(a["y"]! + a["h"]!, b["y"]! + b["h"]!)
    let intersection = max(0, right-left) * max(0, top-bottom)
    return intersection / max(0.00001, min(a["w"]! * a["h"]!, b["w"]! * b["h"]!))
}
while let line = readLine() {
    autoreleasepool {
        guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: line) as CFURL, nil), let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { print("{\"error\":true}"); fflush(stdout); return }
        var found = detections(image, x: 0, y: 0, scale: 1)
        let width = image.width / 2, height = image.height / 2
        for row in 0..<2 {
            for col in 0..<2 {
                let rect = CGRect(x: col * width, y: row * height, width: width, height: height)
                if let tile = image.cropping(to: rect) {
                    found += detections(tile, x: Double(col) * 0.5, y: Double(1-row) * 0.5, scale: 0.5)
                }
            }
        }
        found.sort { $0["confidence"]! > $1["confidence"]! }
        var unique: [[String: Double]] = []
        for item in found { if !unique.contains(where: { overlap(item, $0) > 0.5 }) { unique.append(item) } }
        let data = try! JSONSerialization.data(withJSONObject: ["detections": unique])
        print(String(data: data, encoding: .utf8)!)
        fflush(stdout)
    }
}
