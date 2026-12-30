"""Keeps personal values from leaving the home."""

import os

# Reason: onnxruntime reports its use to Microsoft by default, and only reads this once, when it's imported
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
