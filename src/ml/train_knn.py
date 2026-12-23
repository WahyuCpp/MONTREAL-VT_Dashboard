"""Train K-Nearest Neighbors (KNN) classifier for motor fault condition classification."""
from pathlib import Path
from typing import Tuple, Dict, Any
import pandas as pd
import numpy as np
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.neighbors import KNeighborsClassifier
from config.main_config import TRAINING_DATA_DIR
from config.ml_config import HYPERPARAMETERS, TEST_SIZE, RANDOM_STATE
from src.ml.dataset_loader import split_train_test_grouped
from src.ml.evaluate_models import evaluate_classifier
from src.ml.model_utils import save_model
from src.utils.logger import get_logger

logger = get_logger("train_knn", "ml.log")

def train_knn(
    features_csv: str | Path = TRAINING_DATA_DIR / "training_features.csv",
) -> Tuple[Pipeline, Dict[str, Any]]:
    """Train K-Nearest Neighbors classifier with StandardScaler pipeline."""
    df = pd.read_csv(features_csv)

    meta_cols = ["source_file", "segment_number", "fault_label"]
    feature_cols = [c for c in df.columns if c not in meta_cols]

    X = df[feature_cols].values
    y = df["fault_label"].values
    groups = df["source_file"].values

    train_idx, test_idx = split_train_test_grouped(
        X, y, groups, test_size=TEST_SIZE, random_state=RANDOM_STATE
    )

    X_train, X_test = X[train_idx], X[test_idx]
    y_train, y_test = y[train_idx], y[test_idx]

    # Adjust n_neighbors if training set is small
    params = dict(HYPERPARAMETERS["knn"])
    n_samples_train = len(X_train)
    if params.get("n_neighbors", 5) > n_samples_train:
        params["n_neighbors"] = max(1, n_samples_train)

    pipeline = Pipeline([
        ("scaler", StandardScaler()),
        ("classifier", KNeighborsClassifier(**params)),
    ])

    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    classes = pipeline.named_steps["classifier"].classes_.tolist()
    metrics = evaluate_classifier(y_test, y_pred, labels=classes)

    save_model(
        model=pipeline,
        model_name="knn",
        feature_names=feature_cols,
        classes=classes,
        metrics=metrics,
        hyperparameters=params,
    )

    logger.info("Trained KNN: Accuracy=%.4f, F1-macro=%.4f", metrics["accuracy"], metrics["f1_macro"])
    print("\n[KNN Results]")
    print(f"Accuracy: {metrics['accuracy']:.4f}")
    print(f"Precision (macro): {metrics['precision_macro']:.4f}")
    print(f"Recall (macro): {metrics['recall_macro']:.4f}")
    print(f"F1-score (macro): {metrics['f1_macro']:.4f}")

    return pipeline, metrics


if __name__ == "__main__":
    train_knn()

