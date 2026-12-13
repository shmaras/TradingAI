@echo off
if exist "%USERPROFILE%\TradingAI-Research\Research.html" (
  start "" "%USERPROFILE%\TradingAI-Research\Research.html"
) else (
  echo Research report unavailable. Check TradingAI-Market-Research.
  pause
)
