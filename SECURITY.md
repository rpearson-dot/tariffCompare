# Security

Tariff Compare is meant for a household, reached over a private network (a tailnet or the home LAN), never the open internet.

- One shared token (`TC_API_TOKEN`) guards the page and API. Unset, the API refuses every request.
- Octopus account keys and meter readings are held in memory for at most 30 minutes and never written to disk or logs.
- A bill's PDF is read on this server: nothing from it is sent anywhere or kept.
- Screenshots and PDFs given to **Read** are sent to Anthropic's API only when `TC_ANTHROPIC_API_KEY` is set and you press it.
- The image runs as an unprivileged user, signed with cosign, with SBOMs attached to each release.

Report a problem privately through GitHub's "Report a vulnerability" on this repository.
