#!/usr/bin/env bash
# Prints a short-lived Anthropic access token on stdout, and nothing else there.
#
# Exchanges the job's GitHub OIDC token through an Anthropic federation rule. Every call uses a
# fresh GitHub token, because Anthropic accepts each one only once. The access token lasts about
# ten minutes: at most twice what is left of GitHub's five-minute token.
#
# Needs `id-token: write` on the job, plus ANTHROPIC_FEDERATION_RULE_ID,
# ANTHROPIC_ORGANIZATION_ID and ANTHROPIC_SERVICE_ACCOUNT_ID. ANTHROPIC_WORKSPACE_ID is optional.
# Never write the token to a log or an artifact.
set -euo pipefail

: "${ACTIONS_ID_TOKEN_REQUEST_URL:?the job needs id-token: write}"
: "${ACTIONS_ID_TOKEN_REQUEST_TOKEN:?the job needs id-token: write}"
: "${ANTHROPIC_FEDERATION_RULE_ID:?}" "${ANTHROPIC_ORGANIZATION_ID:?}" "${ANTHROPIC_SERVICE_ACCOUNT_ID:?}"

jwt=$(curl -sSf --retry 3 --max-time 20 \
  -H "Authorization: Bearer $ACTIONS_ID_TOKEN_REQUEST_TOKEN" \
  "$ACTIONS_ID_TOKEN_REQUEST_URL&audience=https://api.anthropic.com" | jq -er .value)

# No retry here: a repeated exchange of the same GitHub token is refused.
response=$(JWT="$jwt" jq -n '{
    grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
    assertion: env.JWT,
    federation_rule_id: env.ANTHROPIC_FEDERATION_RULE_ID,
    organization_id: env.ANTHROPIC_ORGANIZATION_ID,
    service_account_id: env.ANTHROPIC_SERVICE_ACCOUNT_ID
  } + (if (env.ANTHROPIC_WORKSPACE_ID // "") != "" then {workspace_id: env.ANTHROPIC_WORKSPACE_ID} else {} end)' |
  curl -sS --max-time 30 -H 'content-type: application/json' -d @- https://api.anthropic.com/v1/oauth/token)

token=$(jq -r '.access_token // empty' <<<"$response" 2>/dev/null || true)
if [[ -z "$token" ]]; then
  echo "Anthropic token exchange failed: $(jq -r '.error.message // "no error message"' <<<"$response" 2>/dev/null || echo 'unreadable response')." \
    "The deny reason is in the Claude Console, Workload identity, History." >&2
  exit 1
fi
printf '%s\n' "$token"
