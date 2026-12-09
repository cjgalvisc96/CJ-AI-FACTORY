# demo-app

Pilot service of the CJ AI Factory. Changes arrive as pull requests opened by the factory's
coding agent; CI tests, scans, builds, signs and pushes the image, then reports the image
digest as the `factory/image` commit status, which the release agent promotes through GitOps.

    python3 -m unittest discover -s tests -t .
    python3 -m app.server
