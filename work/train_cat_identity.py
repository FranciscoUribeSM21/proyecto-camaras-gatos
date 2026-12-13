"""Train only a small classification head; keep the pretrained visual backbone frozen."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import re

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
import torch
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights

from cat_identity import tensor, backbone, normalize, combine_features, LABELS

FOLDER = Path(__file__).parent
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.heic'}


def photos(directory):
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)


def augment(image, index):
    if index == 0:
        return image
    rng = random.Random(index * 13 + image.width + image.height)
    image = ImageOps.mirror(image) if index % 2 else image.copy()
    if index % 3 == 0:
        w, h = image.size
        border = rng.uniform(0.02, 0.07)
        image = image.crop((int(w * border), int(h * border), int(w * (1 - border)), int(h * (1 - border))))
    image = ImageEnhance.Brightness(image).enhance(rng.uniform(0.75, 1.25))
    image = ImageEnhance.Contrast(image).enhance(rng.uniform(0.8, 1.2))
    return image


def extract(model, images):
    with torch.inference_mode():
        result = []
        for i in range(0, len(images), 24):
            result.append(model(torch.stack(images[i:i + 24])).numpy())
        return normalize(np.concatenate(result))


def fit(x, y, steps=650):
    torch.manual_seed(17)
    head = torch.nn.Linear(x.shape[1], len(LABELS))
    weights = torch.tensor([len(y) / max(1, len(LABELS) * sum(y == i)) for i in range(len(LABELS))], dtype=torch.float32)
    loss = torch.nn.CrossEntropyLoss(weight=weights, label_smoothing=0.03)
    optimizer = torch.optim.AdamW(head.parameters(), lr=0.04, weight_decay=0.01)
    features = torch.tensor(x, dtype=torch.float32)
    labels = torch.tensor(y, dtype=torch.long)
    for _ in range(steps):
        optimizer.zero_grad()
        value = loss(head(features), labels)
        value.backward()
        optimizer.step()
    return head.eval()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path.home() / 'Desktop/Proyecto camaras')
    args = p.parse_args()
    torch.set_num_threads(2)
    np.random.seed(17)
    random.seed(17)
    weights = FOLDER / 'models/mobilenet_v3_small.pth'
    if not weights.exists():
        weights.parent.mkdir(exist_ok=True)
        torch.save(mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.DEFAULT).state_dict(), weights)
    model = backbone(weights)
    records = []
    images = []
    for folder, label in [('Pheobe', 1), ('Kobe', 2), ('María elsa', 3)]:
        for path in photos(args.root / 'fotos editadas' / folder):
            image = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
            records.append({'source': str(path), 'label': label, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
            images.append(image.copy())
    known_count = len(records)
    # Explicitly labelled empty scenes provide a background/rejection class.
    negatives = photos(args.root / 'fotos originales/patio sin gatos')
    for path in negatives:
        image = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
        w, h = image.size
        for crop_index, rect in enumerate([(0, 0, w, h), (0, 0, w//2, h//2), (w//2, h//2, w, h), (0, h//2, w//2, h)]):
            records.append({'source': str(path), 'label': 0, 'negative_group': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest() + str(crop_index)})
            images.append(image.crop(rect))
    print('Extracting',known_count,'cat crops and',len(records)-known_count,'background crops',flush=True)
    originals = combine_features(extract(model, [tensor(image) for image in images]), images)
    # Keep duplicate/near-duplicate pictures and crops of the same source together.
    parent = list(range(len(records)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(len(records)):
        for j in range(i):
            if records[i]['label'] != records[j]['label']:
                continue
            same_negative = records[i].get('negative_group') and records[i].get('negative_group') == records[j].get('negative_group')
            if records[i]['sha256'] == records[j]['sha256'] or same_negative or float(originals[i] @ originals[j]) >= 0.96:
                parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i, record in enumerate(records):
        groups[(record['label'], find(i))].append(i)
    # Greedy balance by class; no augmented version of a held-out crop enters training.
    folds = np.zeros(len(records), dtype=np.int64)
    for label in range(len(LABELS)):
        totals = [0, 0, 0]
        for key, members in sorted(groups.items(), key=lambda item: -len(item[1])):
            if key[0] != label:
                continue
            fold = int(np.argmin(totals)); totals[fold] += len(members)
            folds[members] = fold
    augmented, augmented_images, indices = [], [], []
    for i, image in enumerate(images):
        for version in range(6):
            variant = augment(image, version)
            augmented.append(tensor(variant)); augmented_images.append(variant); indices.append(i)
    features = combine_features(extract(model, augmented), augmented_images)
    indices = np.array(indices)
    y = np.array([r['label'] for r in records])
    print('Groups',dict(Counter(LABELS[key[0]] for key in groups)),flush=True)
    probabilities = np.zeros((len(records), len(LABELS)), dtype=np.float32)
    similarities = np.zeros((len(records), len(LABELS)), dtype=np.float32)
    for fold in range(3):
        train_mask = folds[indices] != fold
        head = fit(features[train_mask], y[indices[train_mask]])
        test_ids = np.flatnonzero(folds == fold)
        with torch.inference_mode():
            probabilities[test_ids] = torch.softmax(head(torch.tensor(originals[test_ids])), dim=1).numpy()
        for label in range(len(LABELS)):
            reference = originals[(folds != fold) & (y == label)]
            similarities[test_ids, label] = (originals[test_ids] @ reference.T).max(axis=1) if len(reference) else 0
        print('Validation fold',fold+1,'images',len(test_ids),flush=True)
    predicted = probabilities.argmax(axis=1)
    ordered = np.sort(probabilities, axis=1)
    # Fixed conservative gate. Validation measures rejection rather than tuning to a held-out answer.
    threshold, margin, minimum_similarity = 0.80, 0.28, 0.75
    accepted = (predicted != 0) & (ordered[:, -1] >= threshold) & (ordered[:, -1]-ordered[:, -2] >= margin) & (similarities[np.arange(len(y)), predicted] >= minimum_similarity)
    by_class = {}
    for label in range(len(LABELS)):
        mask = y == label
        by_class[LABELS[label]] = {'images': int(mask.sum()), 'top1_correct': int(((predicted == y) & mask).sum()),
                                 'named_correctly': int((accepted & (predicted == y) & mask).sum()),
                                 'wrong_names': int((accepted & (predicted != y) & mask).sum()),
                                 'rejected': int((~accepted & mask).sum())}
    final = fit(features, y[indices])
    checkpoint = {'format': 2, 'architecture': 'mobilenet_v3_small_frozen_linear_with_coat_tones', 'labels': list(LABELS),
                  'backbone': model.state_dict(), 'weight': final.weight.detach(), 'bias': final.bias.detach(),
                  'references': torch.tensor(originals), 'reference_labels': torch.tensor(y),
                  'probability_threshold': threshold, 'margin_threshold': margin, 'minimum_similarity': minimum_similarity,
                  'known_crops': known_count, 'created_at': datetime.now().isoformat(timespec='seconds')}
    output = FOLDER / 'cat_identity.pth'
    temporary = output.with_suffix('.tmp'); torch.save(checkpoint, temporary); temporary.replace(output)
    report = {'known_crops': known_count, 'background_crops': len(records)-known_count, 'groups': len(groups),
              'method': '3-fold grouped cross-validation. Near duplicates cosine>=0.96 and all augmentations remain in the same fold. Same-day dataset, not an independent session. Final classifier uses all crops. Scores are not calibrated probabilities for unknown animals.',
              'validation': by_class, 'details': [{**r, 'fold': int(folds[i]), 'prediction': LABELS[int(predicted[i])], 'accepted': bool(accepted[i]), 'nearest_similarity': float(similarities[i, predicted[i]]), 'scores': probabilities[i].tolist()} for i,r in enumerate(records)]}
    (FOLDER/'identity-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(by_class,ensure_ascii=False,indent=2),flush=True)
    print('Saved',output,flush=True)

if __name__ == '__main__':
    main()
