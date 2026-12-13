@echo off
if exist "%USERPROFILE%\TradingAI-Research\paper\Paper.html" (
  start "" "%USERPROFILE%\TradingAI-Research\paper\Paper.html"
) else (
  echo Paper report unavailable. Check TradingAI-Paper.
  pause
)
