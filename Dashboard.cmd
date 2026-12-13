@echo off
if exist "%LOCALAPPDATA%\TradingAI-Live\Dashboard.html" (
  start "" "%LOCALAPPDATA%\TradingAI-Live\Dashboard.html"
) else (
  echo No dashboard found. Check the TradingAI-Live-ReadOnly task.
  pause
)
