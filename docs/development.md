# Development guide

This project is in active development. The repository’s [architecture guide](architecture.md) describes its main components, while this page covers the contributor workflow.

## Set up a local environment

The supported baseline is Ubuntu 24.04 LTS or Ubuntu 26.04 LTS with Python 3.10 or newer.

```shell
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

For browser journeys, install Playwright and its Chromium browser as described in [browser regression testing](browser-regression.md). Reader browser checks also use the pinned local PDF.js distribution documented there.

## Make and check a change

Keep changes focused. For a code change, run the affected fixture-backed checks first. The CI workflow runs the repository’s complete verification matrix, including Python and browser checks. Do not use live archives, private credentials, or production content as test fixtures.

For documentation changes, check relative links, examples, and the rendered Markdown. Screenshots should come from the running application with synthetic or otherwise approved demo data; remove any hostnames, credentials, personal information, or private administrator details before committing them.

## Deployment

Passing CI does not itself deploy the application. Deployment requires the project’s separate safeguards and explicit operator authorization. See [deployment instructions](../deploy/README.md).
