# Website Email Extractor

A Streamlit app for non-technical users. Upload an Excel workbook containing a column of website URLs, select the worksheet and URL column, then download the original data with one added `Emails` column.

## Features

- Excel upload, worksheet selection, and URL-column selection
- Live progress bar and a scrolling log window
- Preserves every original data column and adds `Emails`
- Visits the main page and one likely contact page
- Skips invalid, non-ASCII, unavailable, or blocked URLs without stopping the job
- Downloads a new `.xlsx` file when complete

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Then open the local address shown by Streamlit, usually `http://localhost:8501`.

## Notes

- The app gathers public email addresses found in website HTML. JavaScript-only contact details may not be visible.
- Only standard ASCII/English-letter domains are processed. Invalid cells, email addresses, and Cyrillic domains are skipped.
- Use a delay between sites to avoid placing unnecessary load on their servers.
