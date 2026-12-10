#!/bin/bash

# ============================================
# PMS Health Check Script (no Docker)
# ============================================

# Configuration
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8010}"
WEB_URL="${WEB_URL:-http://127.0.0.1:3010}"
TIMEOUT=5
SLACK_WEBHOOK="${SLACK_WEBHOOK_URL:-}"
EMAIL_TO="${ALERT_EMAIL:-}"
SERVICES=(pms-backend pms-web pms-celery-worker pms-celery-beat)

# Exit codes
EXIT_OK=0
EXIT_WARNING=1
EXIT_CRITICAL=2

# Check functions
check_backend() {
    # X-Forwarded-Proto stops Django's HTTPS redirect for this local call
    local response=$(curl -s -o /dev/null -w "%{http_code}" --max-time $TIMEOUT \
        -H "X-Forwarded-Proto: https" "$BACKEND_URL/health/" 2>/dev/null)

    if [ "$response" = "200" ]; then
        echo "✓ Backend is responding (HTTP $response)"
        return $EXIT_OK
    else
        echo "✗ Backend health check failed (HTTP $response)"
        return $EXIT_CRITICAL
    fi
}

check_web() {
    local response=$(curl -s -o /dev/null -w "%{http_code}" --max-time $TIMEOUT "$WEB_URL/" 2>/dev/null)

    if [ "$response" = "200" ] || [ "$response" = "307" ] || [ "$response" = "308" ]; then
        echo "✓ Web app is responding (HTTP $response)"
        return $EXIT_OK
    else
        echo "✗ Web app health check failed (HTTP $response)"
        return $EXIT_CRITICAL
    fi
}

check_services() {
    local failed=0
    for s in "${SERVICES[@]}"; do
        if systemctl is-active --quiet "$s"; then
            echo "✓ Service $s is running"
        else
            echo "✗ Service $s is NOT running"
            failed=1
        fi
    done
    return $([ $failed -eq 0 ] && echo $EXIT_OK || echo $EXIT_CRITICAL)
}

check_database() {
    if pg_isready -h localhost -q; then
        echo "✓ Database is responding"
        return $EXIT_OK
    else
        echo "✗ Database is not responding"
        return $EXIT_CRITICAL
    fi
}

check_redis() {
    if redis-cli ping 2>/dev/null | grep -q PONG; then
        echo "✓ Redis is responding"
        return $EXIT_OK
    else
        echo "✗ Redis is not responding"
        return $EXIT_CRITICAL
    fi
}

check_disk_space() {
    local usage=$(df -h / | awk 'NR==2 {print $5}' | sed 's/%//')

    if [ "$usage" -lt 80 ]; then
        echo "✓ Disk space is OK ($usage% used)"
        return $EXIT_OK
    elif [ "$usage" -lt 90 ]; then
        echo "⚠ Disk space warning ($usage% used)"
        return $EXIT_WARNING
    else
        echo "✗ Disk space critical ($usage% used)"
        return $EXIT_CRITICAL
    fi
}

check_memory() {
    local usage=$(free | awk 'NR==2 {printf "%.0f", $3/$2 * 100}')

    if [ "$usage" -lt 80 ]; then
        echo "✓ Memory usage is OK ($usage% used)"
        return $EXIT_OK
    elif [ "$usage" -lt 90 ]; then
        echo "⚠ Memory usage warning ($usage% used)"
        return $EXIT_WARNING
    else
        echo "✗ Memory usage critical ($usage% used)"
        return $EXIT_CRITICAL
    fi
}

send_alert() {
    local message="$1"

    # Send to Slack if webhook is configured
    if [ -n "$SLACK_WEBHOOK" ]; then
        curl -X POST -H 'Content-type: application/json' \
            --data "{\"text\":\"🚨 PMS Alert: $message\"}" \
            "$SLACK_WEBHOOK" 2>/dev/null
    fi

    # Send email if configured
    if [ -n "$EMAIL_TO" ]; then
        echo "$message" | mail -s "PMS Health Check Alert" "$EMAIL_TO"
    fi
}

# Main health check
main() {
    echo "PMS Health Check - $(date)"
    echo "================================"

    local exit_code=$EXIT_OK
    local errors=""

    # Run checks
    if ! check_services; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- A pms-* service is down"
    fi

    if ! check_backend; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Backend is down"
    fi

    if ! check_web; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Web app is down"
    fi

    if ! check_database; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Database is down"
    fi

    if ! check_redis; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Redis is down"
    fi

    check_disk_space
    if [ $? -eq $EXIT_CRITICAL ]; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Disk space critical"
    fi

    check_memory
    if [ $? -eq $EXIT_CRITICAL ]; then
        exit_code=$EXIT_CRITICAL
        errors="$errors\n- Memory usage critical"
    fi

    echo "================================"

    # Send alerts if needed
    if [ $exit_code -eq $EXIT_CRITICAL ]; then
        echo "❌ Health check FAILED"
        send_alert "Health check failed:$errors"
    elif [ $exit_code -eq $EXIT_WARNING ]; then
        echo "⚠️  Health check WARNING"
    else
        echo "✅ All systems operational"
    fi

    exit $exit_code
}

# Run health check
main
