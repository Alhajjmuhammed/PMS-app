#!/bin/bash

# ============================================
# PMS Monitoring Script
# Collects metrics and sends to monitoring service
# ============================================

# Configuration
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8010}"
METRICS_FILE="/var/log/hotel_pms/metrics.log"

# Timestamp
TIMESTAMP=$(date +%s)

# Collect metrics
collect_metrics() {
    local metrics=""
    
    # System metrics
    local cpu_usage=$(top -bn1 | grep "Cpu(s)" | sed "s/.*, *\([0-9.]*\)%* id.*/\1/" | awk '{print 100 - $1}')
    local mem_usage=$(free | awk 'NR==2{printf "%.2f", $3*100/$2 }')
    local disk_usage=$(df -h / | awk 'NR==2{print $5}' | sed 's/%//')
    
    # Service metrics (systemd main process of each service)
    local backend_pid=$(systemctl show -p MainPID --value pms-backend 2>/dev/null)
    local db_pid=$(systemctl show -p MainPID --value postgresql 2>/dev/null)
    if [ -n "$backend_pid" ] && [ "$backend_pid" != "0" ]; then
        local backend_cpu=$(ps -o %cpu= -p "$backend_pid" | tr -d ' ')
        local backend_mem=$(ps -o %mem= -p "$backend_pid" | tr -d ' ')
    fi
    if [ -n "$db_pid" ] && [ "$db_pid" != "0" ]; then
        local db_cpu=$(ps -o %cpu= -p "$db_pid" | tr -d ' ')
        local db_mem=$(ps -o %mem= -p "$db_pid" | tr -d ' ')
    fi

    # Application metrics (response time)
    local response_time=$(curl -o /dev/null -s -w '%{time_total}\n' -H "X-Forwarded-Proto: https" "$BACKEND_URL/health/" 2>/dev/null)
    
    # Build metrics JSON
    metrics=$(cat <<EOF
{
    "timestamp": $TIMESTAMP,
    "system": {
        "cpu_usage": $cpu_usage,
        "memory_usage": $mem_usage,
        "disk_usage": $disk_usage
    },
    "services": {
        "backend_cpu": ${backend_cpu:-0},
        "backend_memory": ${backend_mem:-0},
        "db_cpu": ${db_cpu:-0},
        "db_memory": ${db_mem:-0}
    },
    "application": {
        "response_time": $response_time
    }
}
EOF
)
    
    echo "$metrics"
}

# Log metrics
log_metrics() {
    local metrics="$1"
    echo "$metrics" >> "$METRICS_FILE"
    
    # Keep only last 7 days of logs
    find "$(dirname "$METRICS_FILE")" -name "metrics.log" -mtime +7 -delete
}

# Send to monitoring service (optional)
send_to_monitoring() {
    local metrics="$1"
    
    # Example: Send to custom monitoring endpoint
    if [ -n "$MONITORING_URL" ]; then
        curl -X POST -H "Content-Type: application/json" \
            -d "$metrics" \
            "$MONITORING_URL" 2>/dev/null
    fi
    
    # Example: Send to Prometheus Pushgateway
    if [ -n "$PUSHGATEWAY_URL" ]; then
        echo "$metrics" | curl --data-binary @- "$PUSHGATEWAY_URL/metrics/job/pms" 2>/dev/null
    fi
}

# Main
main() {
    local metrics=$(collect_metrics)
    log_metrics "$metrics"
    send_to_monitoring "$metrics"
    
    # Print to stdout for debugging
    echo "$metrics"
}

main
