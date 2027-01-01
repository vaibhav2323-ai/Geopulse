"""The forecast must leave processor cores to the language model, or both stall."""
import os

from terramind.growth_prediction import _half_the_cores


def test_forecast_uses_half_the_cores_and_gives_them_back():
    from threadpoolctl import threadpool_info

    def threads():
        return [p["num_threads"] for p in threadpool_info() if p["user_api"] == "openmp"]

    import sklearn.ensemble  # noqa: F401
    before = threads()
    with _half_the_cores():
        assert before and max(threads()) <= max(1, (os.cpu_count() or 2) // 2)
    assert threads() == before
