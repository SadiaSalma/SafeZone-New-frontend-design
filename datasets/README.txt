SafeZone datasets (Dhaka crime reports from newspapers). Moved here from the Desktop on 7 Dec 2026.

SafeZone_Dhaka_news_crimes_2013_2026_full.csv                 File A - 2,172 Dhaka crimes from newspaper links/headlines
                                                              (The Daily Star, Dhaka Tribune, Prothom Alo), 2013-2026.
dhaka oursorce .csv                                           File B - 838 theft-type Dhaka news reports (team-collected).
SafeZone_Dhaka_crimes_MERGED_real_and_synthetic_time.csv      A + B merged, 3,010 rows, 41 columns, with incident date/time
                                                              (real from the article where given, otherwise simulated and
                                                              marked). THIS is the file the ML notebook trains on and the
                                                              Crime statistics page is counted from.

Used by:
  ml-crime-analysis/colab/crime_mix_notebook.ipynb   (upload the MERGED file to Colab)
  api/scripts/import_news_figures.py                 .venv\Scripts\python.exe -m scripts.import_news_figures "..\datasets\SafeZone_Dhaka_crimes_MERGED_real_and_synthetic_time.csv"
How they were made: ml-crime-analysis/*.md (steps 1-4). The in-between versions (_ARTICLE_TIME, _ENRICHED) stay on the Desktop.
