@echo off
if exist "%USERPROFILE%\TradingAI-Research\validation\Benchmark.html" (
  start "" "%USERPROFILE%\TradingAI-Research\validation\Benchmark.html"
) else (
  echo Run Replay.ps1 to generate the retrospective study.
  pause
)
