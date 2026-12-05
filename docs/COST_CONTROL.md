# Cost control

Repository setup, local parsing/rendering, and tests are intended to work without a paid provider call. The local AI workflow will use the user's own API credentials and may incur provider charges billed separately from a ChatGPT subscription. ChatGPT-assisted use does not use this project's API key.

Future implementation should minimize calls, make chunking and model choice explicit, and report usage where available. No hosted infrastructure or telemetry is planned.

Local Mode will allow optional per-account spending limits and user-ordered fallback. Reports will distinguish provider-reported quota exhaustion from temporary rate limits and local budget limits. Estimated costs will use available model pricing metadata and clearly identify estimates; unknown prices will not be fabricated. A configured weaker fallback may be used only with an explicit record and report of the model change.
