"""Synthetic ASGI target for native launches in the local load check."""
from tools.load_check import _with_worker_readiness, benchmark_app

app = _with_worker_readiness(benchmark_app())
