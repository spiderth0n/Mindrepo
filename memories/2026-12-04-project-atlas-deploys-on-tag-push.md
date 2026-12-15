---
date: 2026-12-04
tags: [project-atlas, deploy]
source: runbook
---

Project Atlas deploys through GitHub Actions whenever a tag matching v* is pushed. The deploy job needs the ATLAS_DEPLOY_KEY secret, which lives in repo settings.
