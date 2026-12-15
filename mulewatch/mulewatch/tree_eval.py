"""Zero-dependency scorer: walks the LightGBM trees from model.json (lightgbm dump_model).
Lets the streaming consumer score anywhere, even where onnxruntime has no wheel, and gives a
second, independent implementation to check the ONNX export against."""
from __future__ import annotations

import json
import math


class TreeModel:
    def __init__(self, path_or_dict):
        d = json.load(open(path_or_dict)) if isinstance(path_or_dict, str) else path_or_dict
        self.trees = [t["tree_structure"] for t in d["tree_info"]]
        self.features = d["feature_names"]

    @staticmethod
    def _walk(node, x):
        while "leaf_value" not in node:
            v = x[node["split_feature"]]
            if v is None or (isinstance(v, float) and math.isnan(v)):
                go_left = node.get("default_left", True)
            else:
                go_left = v <= node["threshold"]
            node = node["left_child"] if go_left else node["right_child"]
        return node["leaf_value"]

    def raw(self, x):
        return sum(self._walk(t, x) for t in self.trees)

    def predict(self, x):
        return 1.0 / (1.0 + math.exp(-self.raw(x)))

    def contributions(self, x):
        """Per-feature contributions to the raw score (Saabas path attribution): fast enough to
        explain every payment at serve time, without SHAP libraries."""
        contrib = [0.0] * len(self.features)
        for t in self.trees:
            node = t
            while "leaf_value" not in node:
                v = x[node["split_feature"]]
                go_left = node.get("default_left", True) if v is None else v <= node["threshold"]
                child = node["left_child"] if go_left else node["right_child"]
                child_val = child["leaf_value"] if "leaf_value" in child else child["internal_value"]
                contrib[node["split_feature"]] += child_val - node["internal_value"]
                node = child
        return contrib
