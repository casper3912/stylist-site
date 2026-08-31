# Auto-written by agtest: deterministic Hypothesis profile.
try:
    from hypothesis import settings, HealthCheck
    settings.register_profile(
        "agtest_deterministic",
        derandomize=True, database=None, deadline=None, max_examples=1000,
        suppress_health_check=[HealthCheck.too_slow],
    )
    settings.load_profile("agtest_deterministic")
except Exception:
    pass
