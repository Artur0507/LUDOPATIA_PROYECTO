from abc import ABC, abstractmethod
from typing import Dict
import numpy as np
from scipy.stats import poisson
from sklearn.metrics import log_loss, accuracy_score


class PredictionStrategy(ABC):
    """Interfaz del Patrón Strategy para modelos de predicción deportiva."""

    @abstractmethod
    def predict(self, home_profile: Dict, away_profile: Dict, league_avgs: Dict) -> Dict:
        pass


class PoissonPredictionStrategy(PredictionStrategy):
    """Calcula probabilidades 1X2 mediante Distribución de Poisson bivariada independiente."""

    def __init__(self, max_goals: int = 8, form_weight: float = 0.30):
        self.max_goals = max_goals
        self.form_weight = form_weight

    @staticmethod
    def _poisson_1x2(lambda_home: float, lambda_away: float, max_goals: int):
        goals_range = np.arange(0, max_goals + 1)
        p_home_goals = poisson.pmf(goals_range, lambda_home)
        p_away_goals = poisson.pmf(goals_range, lambda_away)
        score_matrix = np.outer(p_home_goals, p_away_goals)

        prob_home = float(np.sum(np.tril(score_matrix, -1)))
        prob_draw = float(np.sum(np.diag(score_matrix)))
        prob_away = float(np.sum(np.triu(score_matrix, 1)))

        total = prob_home + prob_draw + prob_away
        p_h = round((prob_home / total) * 100, 1)
        p_d = round((prob_draw / total) * 100, 1)
        p_a = round(100.0 - p_h - p_d, 1)
        return p_h, p_d, p_a

    def predict(self, home_profile: Dict, away_profile: Dict, league_avgs: Dict) -> Dict:
        avg_home = max(float(league_avgs.get("avg_home_goals", 1.45)), 0.25)
        avg_away = max(float(league_avgs.get("avg_away_goals", 1.15)), 0.25)

        has_home = bool(home_profile.get("has_data")) and int(home_profile.get("played", 0)) > 0
        has_away = bool(away_profile.get("has_data")) and int(away_profile.get("played", 0)) > 0

        if not has_home or not has_away:
            lambda_h = float(np.clip(avg_home, 0.25, 4.5))
            lambda_a = float(np.clip(avg_away, 0.25, 4.5))
            p_h, p_d, p_a = self._poisson_1x2(lambda_h, lambda_a, self.max_goals)
            return {
                "home_win": p_h,
                "draw": p_d,
                "away_win": p_a,
                "expected_home_goals": round(lambda_h, 2),
                "expected_away_goals": round(lambda_a, 2),
                "confidence": "Sin datos suficientes",
                "insufficient_data": True,
                "method": "Poisson (promedios históricos de liga por datos insuficientes)",
            }

        h_stats = home_profile["home_stats"]
        a_stats = away_profile["away_stats"]
        h_form = home_profile["recent_form_5"]
        a_form = away_profile["recent_form_5"]

        home_attack = h_stats["avg_gf"] / avg_home
        home_defense = h_stats["avg_ga"] / avg_away
        away_attack = a_stats["avg_gf"] / avg_away
        away_defense = a_stats["avg_ga"] / avg_home

        if h_form["played"] > 0:
            form_h_attack = (h_form["goals_for"] / h_form["played"]) / ((avg_home + avg_away) / 2)
            home_attack = (1 - self.form_weight) * home_attack + self.form_weight * form_h_attack

        if a_form["played"] > 0:
            form_a_attack = (a_form["goals_for"] / a_form["played"]) / ((avg_home + avg_away) / 2)
            away_attack = (1 - self.form_weight) * away_attack + self.form_weight * form_a_attack

        lambda_home = float(np.clip(home_attack * away_defense * avg_home, 0.25, 4.5))
        lambda_away = float(np.clip(away_attack * home_defense * avg_away, 0.25, 4.5))
        p_h, p_d, p_a = self._poisson_1x2(lambda_home, lambda_away, self.max_goals)

        min_played = min(int(home_profile["played"]), int(away_profile["played"]))
        spread = max(p_h, p_d, p_a) - sorted([p_h, p_d, p_a])[1]
        if min_played >= 15 and spread >= 18.0:
            confidence = "Alta"
        elif min_played >= 8:
            confidence = "Media"
        else:
            confidence = "Baja"

        return {
            "home_win": p_h,
            "draw": p_d,
            "away_win": p_a,
            "expected_home_goals": round(lambda_home, 2),
            "expected_away_goals": round(lambda_away, 2),
            "confidence": confidence,
            "insufficient_data": False,
            "method": "Distribución de Poisson ponderada",
        }


def evaluate_backtest(repo, league: str, strategy: PredictionStrategy, test_ratio: float = 0.2) -> Dict:
    df = repo.get_completed_matches(league=league)
    if len(df) < 30:
        return {"error": "Se necesitan al menos 30 partidos históricos para evaluar."}

    split_idx = int(len(df) * (1 - test_ratio))
    test_df = df.iloc[split_idx:]

    y_true, y_pred_class, y_probs = [], [], []
    label_map = {"H": 0, "D": 1, "A": 2}

    for _, row in test_df.iterrows():
        match_date = row["date"]
        h_prof = repo.get_team_profile(row["home_team"], league, before_date=match_date)
        a_prof = repo.get_team_profile(row["away_team"], league, before_date=match_date)
        avgs = repo.get_league_averages(league, before_date=match_date)

        pred = strategy.predict(h_prof, a_prof, avgs)
        probs = [pred["home_win"] / 100.0, pred["draw"] / 100.0, pred["away_win"] / 100.0]

        y_true.append(label_map[row["result"]])
        y_pred_class.append(int(np.argmax(probs)))
        y_probs.append(probs)

    y_probs_arr = np.array(y_probs)
    y_true_onehot = np.eye(3)[y_true]
    brier_score = float(np.mean(np.sum((y_probs_arr - y_true_onehot) ** 2, axis=1)))

    return {
        "train_matches": split_idx,
        "test_matches": len(test_df),
        "accuracy": round(float(accuracy_score(y_true, y_pred_class)) * 100, 2),
        "log_loss": round(float(log_loss(y_true, y_probs_arr)), 4),
        "brier_score": round(brier_score, 4),
    }
