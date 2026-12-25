pipeline {
    agent { label 'built-in' }

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout(true)
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timestamps()
    }

    triggers { pollSCM('H/5 * * * *') }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Validate') {
            steps {
                withCredentials([file(credentialsId: 'agenthub-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh '''
                        set -eu
                        docker version
                        docker compose version
                        docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml config --quiet
                    '''
                }
            }
        }

        stage('Build') {
            steps {
                withCredentials([file(credentialsId: 'agenthub-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh 'docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml build api web test web-test'
                }
            }
        }

        stage('Start dependencies') {
            steps {
                withCredentials([file(credentialsId: 'agenthub-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh '''
                        set -eu
                        docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml up -d --wait --wait-timeout 180 postgres redis minio
                        docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init-vector.sql'
                    '''
                }
            }
        }

        stage('Test') {
            steps {
                withCredentials([file(credentialsId: 'agenthub-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh '''
                        set -eu
                        docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml run --rm --no-deps web-test
                        docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml run --rm --no-deps test
                    '''
                }
            }
        }

        stage('Deploy and verify') {
            steps {
                withCredentials([file(credentialsId: 'agenthub-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh '''
                        set -eu
                        # Có AGENTHUB_DOMAIN trong file env thì deploy kèm Caddy (TLS), chỉ mở cổng 80 và 443.
                        set -- -f infra/docker-compose.yml
                        services="api web"
                        if grep -q '^AGENTHUB_DOMAIN=[^[:space:]]' "$AGENTHUB_ENV_FILE"; then
                            set -- "$@" -f infra/docker-compose.staging.yml
                            services="api web caddy"
                        fi
                        docker compose --env-file "$AGENTHUB_ENV_FILE" "$@" up -d --wait --wait-timeout 180 $services
                        docker compose --env-file "$AGENTHUB_ENV_FILE" "$@" exec -T api python -c "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8000/v1/agents', timeout=5).status == 200"
                        docker compose --env-file "$AGENTHUB_ENV_FILE" "$@" exec -T web node -e "fetch('http://127.0.0.1:3000/v1/agents').then((r) => process.exit(r.ok ? 0 : 1))"
                        docker compose --env-file "$AGENTHUB_ENV_FILE" "$@" ps
                    '''
                }
            }
        }
    }
}
