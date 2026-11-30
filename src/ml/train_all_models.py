"""Train live classifiers and display their comparison table."""
from src.ml.train_decision_tree import train_decision_tree
from src.ml.train_knn import train_knn
from src.ml.evaluate_models import print_comparison_table

def train_and_compare_all():
    print("=" * 70)
    print("MONTREAL-VT: Training and Evaluating Live Models")
    print("=" * 70)

    _, dt_metrics = train_decision_tree()
    _, knn_metrics = train_knn()

    comparison = {
        "Decision Tree": dt_metrics,
        "KNN": knn_metrics,
    }

    print_comparison_table(comparison)

if __name__ == "__main__":
    train_and_compare_all()

