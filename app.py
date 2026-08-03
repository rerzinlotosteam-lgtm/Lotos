"""Streamlit interface for extracting public email addresses from website URLs."""

from __future__ import annotations

from io import BytesIO
import time

import pandas as pd
import streamlit as st

from scraper import process_dataframe


st.set_page_config(page_title="Email Extractor", page_icon="✉️", layout="wide")

st.title("✉️ Website Email Extractor")
st.write(
    "Upload an Excel file, choose its URL column, and download the same data "
    "with an added `Emails` column."
)

with st.sidebar:
    st.header("Processing settings")
    timeout = st.slider("Request timeout (seconds)", 5, 60, 30)
    delay = st.slider("Delay between websites (seconds)", 0.0, 5.0, 1.0, 0.5)
    st.caption("A small delay is kinder to websites and reduces temporary blocks.")

uploaded_file = st.file_uploader("Upload an Excel file", type=["xlsx", "xls"])

if uploaded_file is None:
    st.info("Choose an Excel file to begin.")
    st.stop()

try:
    workbook = pd.ExcelFile(uploaded_file)
except Exception as error:
    st.error(f"This file could not be read as Excel: {error}")
    st.stop()

sheet_name = st.selectbox("Worksheet", workbook.sheet_names)
dataframe = workbook.parse(sheet_name=sheet_name)

if dataframe.empty:
    st.warning("The selected worksheet is empty.")
    st.stop()

url_column = st.selectbox("Column containing website URLs", dataframe.columns)

st.subheader("Preview")
st.dataframe(dataframe.head(20), use_container_width=True)

if st.button("Start email extraction", type="primary", use_container_width=True):
    logs: list[str] = []
    started_at = time.perf_counter()
    progress_bar = st.progress(0, text="Preparing extraction...")
    log_window = st.empty()

    def write_log(message: str) -> None:
        elapsed_seconds = int(time.perf_counter() - started_at)
        minutes, seconds = divmod(elapsed_seconds, 60)
        logs.append(f"[{minutes:02d}:{seconds:02d}] {message}")
        log_window.code("\n".join(logs[-100:]), language=None)

    def update_progress(current: int, total: int) -> None:
        percent = int(current / total * 100) if total else 100
        progress_bar.progress(percent, text=f"Processing website {current} of {total}")

    try:
        result, summary = process_dataframe(
            dataframe,
            url_column,
            timeout=timeout,
            delay=delay,
            log=write_log,
            progress=update_progress,
        )
    except Exception as error:
        st.error(f"Processing stopped: {type(error).__name__}: {error}")
        st.stop()

    progress_bar.progress(100, text="Finished")
    st.success(
        f"Finished {summary.processed} rows. "
        f"Found {summary.emails_found} email address(es); "
        f"{summary.skipped} row(s) were skipped."
    )

    st.subheader("Result preview")
    st.dataframe(result.head(50), use_container_width=True)

    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        result.to_excel(writer, index=False, sheet_name=sheet_name[:31])

    st.download_button(
        "Download Excel with Emails column",
        data=output.getvalue(),
        file_name="emails_extracted.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True,
    )
