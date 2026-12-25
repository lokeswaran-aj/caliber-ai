# Non-secret environment configuration for the Caliber AI hackathon deployment.
# Automatically loaded by infra/scripts/deploy.sh and infra/scripts/destroy.sh
# when ENVIRONMENT=hackathon. Never place secrets or API keys in this file.
project_id  = "saas-template-475718"
region      = "asia-south1"
zone        = "asia-south1-a"
environment = "hackathon"

web_domain = "caliber.lokes.dev"
api_domain = "caliber.backend.lokes.dev"
