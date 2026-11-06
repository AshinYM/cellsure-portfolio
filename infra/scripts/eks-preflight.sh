#!/usr/bin/env bash
# Read-only discovery. Pass an explicit provided context and namespace.
set -euo pipefail
if [[ $# -ne 2 || -z "$1" || -z "$2" ]]; then
  echo 'Usage: bash infra/scripts/eks-preflight.sh CONTEXT NAMESPACE' >&2
  exit 2
fi
ctx=$1
ns=$2
if [[ ! "$ns" =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ ]]; then
  echo 'Invalid namespace' >&2
  exit 2
fi
k=(kubectl --context "$ctx" --namespace "$ns" --request-timeout=10s)
echo 'EKS read-only preflight; Forbidden results should be recorded as questions.'
check() {
  echo
  echo "Check: $*"
  if ! "${k[@]}" "$@"; then
    echo 'UNAVAILABLE: check RBAC, VPN, kubeconfig, or provider settings.'
  fi
}
for resource in deployments services configmaps persistentvolumeclaims; do
  check auth can-i create "$resource"
done
check auth can-i get pods --subresource=log
check auth can-i create pods --subresource=exec
check auth can-i create secrets
check get resourcequotas
check get limitranges
check get persistentvolumeclaims
check get deployments
check get services
check get ingresses
check get storageclasses
check get ingressclasses
# Never list/get Secret objects, print raw kubeconfig, or apply/create resources.
