# Runbook: payments capture failures

## Steps
1. Check the gateway error rate for the capture route in the environment where the failure appears.
2. Compare the retry count in the deployed commit with the value in the runbook (5 attempts since p9d2f77).
3. Escalate to the payments on-call if the decline rate exceeds 1 percent.
