#!/usr/bin/env bash
# Live hardware and benchmark telemetry monitor for Vixana
clear
while true; do
    tput cup 0 0 2>/dev/null || clear
    echo "==================== VIXANA HARDWARE & BENCHMARK MONITOR ===================="
    echo "TIME: $(date +%H:%M:%S)"
    echo "-----------------------------------------------------------------------------"

    # CPU Temp & Utilization
    CPU_TEMP=$(cat /sys/class/thermal/thermal_zone7/temp 2>/dev/null | awk '{printf "%.1f°C", $1/1000}' || echo "N/A")
    CPU_LOAD=$(top -bn1 | grep "Cpu(s)" | awk '{print $2 + $4"%"}' || echo "N/A")
    RAM_USAGE=$(free -h | awk '/Mem:/ {print $3 " / " $2}')
    echo "  CPU Package Temp : $CPU_TEMP | CPU Load: $CPU_LOAD"
    echo "  System RAM Usage : $RAM_USAGE"

    # GPU Status
    echo "-----------------------------------------------------------------------------"
    nvidia-smi --query-gpu=temperature.gpu,power.draw,utilization.gpu,memory.used,memory.total --format=csv,noheader 2>/dev/null | awk -F", " '{printf "  GPU (GTX 1650)   : %s°C | Power: %s | GPU Util: %s\n  GPU VRAM Usage   : %s / %s (Ollama)\n", $1, $2, $3, $4, $5}'

    # Active Benchmark Status
    echo "-----------------------------------------------------------------------------"
    PID=$(pgrep -f "python.*run_openml_benchmark\.py" | head -n1)
    if [ -n "$PID" ]; then
        BENCH_LINE=$(tail -n 20 /home/shady/Vixana/benchmark_run.log 2>/dev/null | grep -E "Running Vixana|STARTING DATASET|completed|trial|Holdout Mean" | tail -n 1)
        echo "  Benchmark Status : RUNNING (PID: $PID)"
        echo "  Latest Activity  : $BENCH_LINE"
    else
        echo "  Benchmark Status : IDLE / STOPPED"
    fi
    echo "============================================================================="
    echo "  (Press Ctrl+C to exit monitor)"
    sleep 2
done
