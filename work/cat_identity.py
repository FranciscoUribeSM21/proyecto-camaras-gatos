"""A portable, locally trained cat identity head over frozen MobileNet features."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps
import torch
from torchvision.models import mobilenet_v3_small
from torchvision.transforms import functional as TF

FOLDER = Path(__file__).parent
LABELS = ('no reconocido', 'Phoebe', 'Kobe', 'María elsa')


def tensor(image):
    image = ImageOps.exif_transpose(image).convert('RGB')
    image = ImageOps.pad(image, (224, 224), method=Image.Resampling.BILINEAR, color=(124, 116, 104))
    return TF.normalize(TF.to_tensor(image), [0.485, 0.456, 0.406], [0.229, 0.224, 0.225])


def backbone(weights):
    model = mobilenet_v3_small(weights=None)
    model.load_state_dict(torch.load(weights, map_location='cpu', weights_only=True))
    model.classifier = torch.nn.Identity()
    model.eval()
    for parameter in model.parameters():
        parameter.requires_grad_(False)
    return model


def normalize(features):
    return features / np.maximum(np.linalg.norm(features, axis=-1, keepdims=True), 1e-8)


def coat_descriptor(image):
    """Neutral coat tones complement shape features without relying on cat names."""
    array = np.asarray(image.convert('RGB').resize((64, 64)), dtype=np.float32) / 255
    high, low = array.max(axis=2), array.min(axis=2)
    saturation = (high - low) / np.maximum(high, .01)
    gray = array @ np.array([.299, .587, .114], dtype=np.float32)
    neutral = saturation < .30
    values = gray[neutral]
    hist = np.histogram(values, bins=12, range=(0, 1))[0].astype(np.float32)
    hist /= max(1, hist.sum())
    parts = [*hist, float(neutral.mean())]
    for ys, xs in [(slice(None), slice(None)), (slice(0,32),slice(0,32)),
                   (slice(0,32),slice(32,64)), (slice(32,64),slice(0,32)), (slice(32,64),slice(32,64))]:
        g, n = gray[ys, xs], neutral[ys, xs]
        parts.extend([float(((g < .25) & n).mean()), float(((g >= .25) & (g < .65) & n).mean()),
                      float(((g >= .65) & n).mean())])
    return np.asarray(parts, dtype=np.float32)


def combine_features(visual, images):
    tones = np.stack([coat_descriptor(image) for image in images])
    return normalize(np.concatenate([normalize(visual), normalize(tones) * .7], axis=1))


class CatIdentity:
    def __init__(self, checkpoint=FOLDER / 'cat_identity.pth'):
        torch.set_num_threads(2)
        data = torch.load(checkpoint, map_location='cpu', weights_only=True)
        if data['format'] != 2:
            raise ValueError('Unsupported identity model')
        self.model = mobilenet_v3_small(weights=None)
        self.model.classifier = torch.nn.Identity()
        self.model.load_state_dict(data['backbone'])
        self.model.eval()
        self.head_weight = data['weight']
        self.head_bias = data['bias']
        self.references = data['references'].numpy()
        self.reference_labels = data['reference_labels'].numpy()
        self.threshold = data['probability_threshold']
        self.margin = data['margin_threshold']
        self.minimum_similarity = data['minimum_similarity']
        self.labels = data['labels']

    @torch.inference_mode()
    def predict(self, image):
        if min(image.size) < 32:
            return {'name': 'no reconocido', 'identity_reason': 'crop_too_small'}
        features = self.model(tensor(image).unsqueeze(0))
        features = torch.tensor(combine_features(features.numpy(), [image]))
        probabilities = torch.softmax(features @ self.head_weight.T + self.head_bias, dim=1)[0]
        ordered = torch.argsort(probabilities, descending=True)
        winner = int(ordered[0])
        probability = float(probabilities[winner])
        gap = probability - float(probabilities[int(ordered[1])])
        refs = self.references[self.reference_labels == winner]
        similarity = float((refs @ features[0].numpy()).max()) if len(refs) else 0.0
        accept = winner != 0 and probability >= self.threshold and gap >= self.margin and similarity >= self.minimum_similarity
        return {'name': self.labels[winner] if accept else 'no reconocido',
                'identity_score': round(probability, 4), 'identity_similarity': round(similarity, 4),
                'identity_reason': 'matched' if accept else 'uncertain'}
