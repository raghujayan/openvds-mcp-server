#!/bin/bash
#
# ScaleOut Cluster Management Script
# Manages the disco-computeserver deployment on AWS EKS
#

set -e

# Configuration
CLUSTER_NAME="aws-tanmoy-hackathon"
REGION="us-east-1"
NAMESPACE="disco-4-0"
DEPLOYMENT="disco-computeserver"
DEFAULT_REPLICAS=8

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if kubeconfig is already set up for this cluster
check_kubeconfig() {
    if kubectl config current-context 2>/dev/null | grep -q "$CLUSTER_NAME"; then
        return 0
    fi
    return 1
}

# Setup kubeconfig (only if needed)
setup_kubeconfig() {
    if check_kubeconfig; then
        log_info "Kubeconfig already configured for $CLUSTER_NAME"
    else
        log_info "Setting up kubeconfig for $CLUSTER_NAME..."
        aws eks --region "$REGION" update-kubeconfig --name "$CLUSTER_NAME"
        log_info "Kubeconfig updated"
    fi
}

# Verify cluster connectivity
verify_connection() {
    log_info "Verifying cluster connection..."
    if kubectl cluster-info &>/dev/null; then
        log_info "Connected to cluster"
        return 0
    else
        log_error "Cannot connect to cluster. Check AWS credentials and permissions."
        return 1
    fi
}

# Get current replica count
get_replicas() {
    kubectl get deployment "$DEPLOYMENT" -n "$NAMESPACE" -o jsonpath='{.spec.replicas}' 2>/dev/null || echo "0"
}

# Get running pod count
get_running_pods() {
    kubectl get pods -n "$NAMESPACE" -l app="$DEPLOYMENT" --field-selector=status.phase=Running -o name 2>/dev/null | wc -l | tr -d ' '
}

# Start the compute servers
start() {
    local replicas="${1:-$DEFAULT_REPLICAS}"

    setup_kubeconfig
    verify_connection || exit 1

    current=$(get_replicas)
    if [ "$current" -ge "$replicas" ]; then
        log_info "Deployment already has $current replicas"
        status
        return 0
    fi

    log_info "Scaling $DEPLOYMENT to $replicas replicas..."
    kubectl scale deployment "$DEPLOYMENT" --replicas="$replicas" -n "$NAMESPACE"

    log_info "Waiting for pods to start (this may take a few minutes if nodes need to scale up)..."

    # Wait for pods with timeout
    local timeout=300
    local elapsed=0
    local interval=10

    while [ $elapsed -lt $timeout ]; do
        running=$(kubectl get pods -n "$NAMESPACE" 2>/dev/null | grep "^$DEPLOYMENT" | grep -c "Running" || echo "0")
        pending=$(kubectl get pods -n "$NAMESPACE" 2>/dev/null | grep "^$DEPLOYMENT" | grep -c "Pending" || echo "0")

        log_info "Status: $running running, $pending pending..."

        if [ "$running" -ge "$replicas" ]; then
            log_info "All $replicas pods are running!"
            status
            return 0
        fi

        sleep $interval
        elapsed=$((elapsed + interval))
    done

    log_warn "Timeout waiting for pods. Current status:"
    status
}

# Stop the compute servers
stop() {
    setup_kubeconfig
    verify_connection || exit 1

    current=$(get_replicas)
    if [ "$current" -eq 0 ]; then
        log_info "Deployment already scaled to 0"
        return 0
    fi

    log_info "Scaling $DEPLOYMENT to 0 replicas..."
    kubectl scale deployment "$DEPLOYMENT" --replicas=0 -n "$NAMESPACE"

    log_info "Waiting for pods to terminate..."
    kubectl wait --for=delete pod -l app="$DEPLOYMENT" -n "$NAMESPACE" --timeout=120s 2>/dev/null || true

    log_info "Compute servers stopped. GPU nodes will scale down automatically in ~10 minutes."
}

# Show status
status() {
    setup_kubeconfig
    verify_connection || exit 1

    echo ""
    log_info "Deployment status:"
    kubectl get deployment "$DEPLOYMENT" -n "$NAMESPACE"

    echo ""
    log_info "Pod status:"
    kubectl get pods -n "$NAMESPACE" | grep -E "^$DEPLOYMENT|NAME" || log_warn "No compute server pods found"

    echo ""
    log_info "Node status (GPU nodes):"
    kubectl get nodes -l node.kubernetes.io/instance-type=g4dn.xlarge 2>/dev/null || log_info "No GPU nodes currently running"
}

# Watch pods
watch_pods() {
    setup_kubeconfig
    verify_connection || exit 1

    log_info "Watching pods (Ctrl+C to exit)..."
    kubectl get pods -n "$NAMESPACE" -w
}

# Show usage
usage() {
    echo "Usage: $0 {start|stop|status|watch}"
    echo ""
    echo "Commands:"
    echo "  start [replicas]  Start compute servers (default: $DEFAULT_REPLICAS replicas)"
    echo "  stop              Stop all compute servers and release resources"
    echo "  status            Show current deployment and pod status"
    echo "  watch             Watch pods in real-time"
    echo ""
    echo "Examples:"
    echo "  $0 start          # Start with 8 replicas"
    echo "  $0 start 4        # Start with 4 replicas"
    echo "  $0 stop           # Stop and release resources"
    echo "  $0 status         # Check current status"
    exit 1
}

# Main
case "${1:-}" in
    start)
        start "$2"
        ;;
    stop)
        stop
        ;;
    status)
        status
        ;;
    watch)
        watch_pods
        ;;
    *)
        usage
        ;;
esac
