#!/usr/bin/env bash
# Settings of this deployment that are its own and no secret. ./scripts/init-env.sh copies this
# file to lib/params.sh (gitignored); fill it in there. Every line is a plain export KEY="value":
# the scripts source the file, and the agent started on the host reads it too.

# Required: provider:model of the chat model, for the provider anthropic, openai or xai (Grok).
# Fill in by hand, e.g. anthropic:claude-sonnet-5-5.
export LLM_MODEL=""

# Optional: provider:model of a stronger model, of LLM_MODEL's provider since it calls with the
# same LLM_API_KEY. An admin (ADMIN_EMAILS) who sends "נסה שוב, אח שלי" (commas, periods,
# exclamation and question marks ignored) gets their last other message answered again by it,
# over the whole conversation; the old reply stays.
# export LLM_RETRY_MODEL="openai:gpt-6.2-astra"

# Optional: how long LLM_MODEL thinks (none, minimal, low, medium or high; a model accepts some of
# them and refuses a call that names another) on the model calls that act on tool results rather
# than read the person's message, every call after a turn's first; blank keeps the provider's
# default. A turn's first call, which reads what the person wrote, keeps the default. An OpenAI
# model takes none; an xAI model always thinks, so low at the least; an Anthropic model takes no
# effort, so leave it blank.
# export LLM_FOLLOW_UP_EFFORT="none"

# Optional: the Google accounts of the admins, comma-separated. An admin may use the retry phrase
# above, and may enter in any chat the average margin on mortgage prime tracks that the Bank of
# Israel publishes each month, which the engine cannot fetch. Production emails them a reminder
# of it on the 2nd, 10th and 20th, from SMTP_USER below, until last month's figure is entered.
export ADMIN_EMAILS=""

# Required: the OAuth client ID of the page's Sign in with Google button, which every ID token
# must name as its audience. Fill in by hand (docs/sign-in.md).
export GOOGLE_CLIENT_ID=""

# Optional: JSON object from a person's lowercase email to the limit that replaces
# AGENT_TURN_LIMIT of stack-params.sh for them.
# export AGENT_TURN_LIMIT_OVERRIDES='{"person@example.com": 50}'

# Optional: the address the README and NOTICE give for a commercial license. Tracked files may
# show this address; the pre-commit hook refuses any other address of this file.
export LICENSE_CONTACT=""

# Optional: the account Grafana sends alert email from and the agent its admins' reminders (its
# password is SMTP_PASS of secrets.sh), and, for the metrics stack, the address the alerts go
# to. Blank sends no alert email, and the rules still evaluate; production's agent, which sends
# the reminders, refuses to start without the account once ADMIN_EMAILS names an admin.
export SMTP_USER=""
export EMAIL_TO=""

# deploy.sh --ec2 only: the stack whose EC2 instance this repo's stack runs on. Blank: this
# repo's stack is a host, with an instance of its own. The host stack of another Docker Compose
# repo (its EC2_STACK): this repo's stack is a guest on that instance, which is deployed first,
# from its own repo, in the account and region of aws-config.sh.
export EC2_HOST_STACK=""
