"""Launcher kept for the Streamlit Cloud deployment, whose entry point is this file.

It simply runs the app in streamlit_app.py. The data exporter lives in src/export_app_data.py.
"""
from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).with_name("streamlit_app.py")), run_name="__main__")
