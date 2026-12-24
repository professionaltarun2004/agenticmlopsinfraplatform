"""Small deterministic baseline/challenger classifier for local churn data."""

from typing import Any, Mapping

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.contracts.types import RunContext, TrainingResult


class SklearnTrainer:
    """Compare a most-frequent baseline with a preprocessed logistic challenger."""

    def train(
        self,
        dataset: pd.DataFrame,
        target_column: str,
        parameters: Mapping[str, Any],
        context: RunContext,
    ) -> TrainingResult:
        """Fit and compare two deterministic candidates on a held-out split."""

        if target_column not in dataset.columns:
            raise ValueError("target column is missing")
        if dataset[target_column].isna().any() or dataset[target_column].nunique() < 2:
            raise ValueError("target must contain at least two non-missing classes")
        if len(dataset) < 8:
            raise ValueError("at least eight rows are required for a local comparison")

        features = dataset.drop(columns=[target_column])
        target = dataset[target_column]
        if features.shape[1] == 0:
            raise ValueError("at least one feature column is required")

        seed = int(parameters.get("random_state", 42))
        test_size = float(parameters.get("test_size", 0.25))
        class_counts = target.value_counts(dropna=False)
        stratify = target if len(class_counts) > 1 and int(class_counts.min()) >= 2 else None
        x_train, x_test, y_train, y_test = train_test_split(
            features,
            target,
            test_size=test_size,
            random_state=seed,
            stratify=stratify,
        )

        baseline = DummyClassifier(strategy="most_frequent")
        baseline.fit(x_train, y_train)

        numeric_columns = [
            column
            for column in features.columns
            if pd.api.types.is_numeric_dtype(features[column].dtype)
        ]
        categorical_columns = [
            column for column in features.columns if column not in numeric_columns
        ]
        transformers: list[tuple[str, Any, list[str]]] = []
        if numeric_columns:
            numeric = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScaler()),
                ]
            )
            transformers.append(("numeric", numeric, numeric_columns))
        if categorical_columns:
            categorical = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="most_frequent")),
                    ("onehot", OneHotEncoder(handle_unknown="ignore")),
                ]
            )
            transformers.append(("categorical", categorical, categorical_columns))

        challenger = Pipeline(
            [
                ("preprocess", ColumnTransformer(transformers=transformers)),
                (
                    "classifier",
                    LogisticRegression(
                        max_iter=int(parameters.get("max_iter", 500)),
                        random_state=seed,
                    ),
                ),
            ]
        )
        challenger.fit(x_train, y_train)

        baseline_predictions = baseline.predict(x_test)
        challenger_predictions = challenger.predict(x_test)
        baseline_f1 = float(f1_score(y_test, baseline_predictions, average="weighted"))
        challenger_f1 = float(f1_score(y_test, challenger_predictions, average="weighted"))
        metrics = {
            "baseline_accuracy": float(accuracy_score(y_test, baseline_predictions)),
            "baseline_f1_weighted": baseline_f1,
            "challenger_accuracy": float(accuracy_score(y_test, challenger_predictions)),
            "challenger_f1_weighted": challenger_f1,
            "test_rows": float(len(y_test)),
        }
        selected_model = "challenger" if challenger_f1 > baseline_f1 else "baseline"
        return TrainingResult(
            metrics=metrics,
            models={"baseline": baseline, "challenger": challenger},
            selected_model=selected_model,
        )
