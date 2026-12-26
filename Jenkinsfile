pipeline {
    agent { label 'built-in' }

    environment {
        // Nginx Proxy Manager dùng IP VPS. Giới hạn hai cổng này cho nguồn proxy tại firewall.
        WEB_BIND_HOST = '0.0.0.0'
        WEB_PORT = '42731'
        API_BIND_HOST = '0.0.0.0'
        API_PORT = '42732'
    }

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
                withCredentials([file(credentialsId: 'cuocthi-env', variable: 'AGENTHUB_ENV_FILE')]) {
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
                withCredentials([file(credentialsId: 'cuocthi-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh 'docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml build api web test web-test'
                }
            }
        }

        stage('Start dependencies') {
            steps {
                withCredentials([file(credentialsId: 'cuocthi-env', variable: 'AGENTHUB_ENV_FILE')]) {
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
                withCredentials([file(credentialsId: 'cuocthi-env', variable: 'AGENTHUB_ENV_FILE')]) {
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
                withCredentials([file(credentialsId: 'cuocthi-env', variable: 'AGENTHUB_ENV_FILE')]) {
                    sh '''
                        set -eu
                        # Nginx Proxy Manager xử lý TLS, không khởi động Caddy trên cổng 80/443.
                        agenthub_compose() {
                            docker compose --env-file "$AGENTHUB_ENV_FILE" -f infra/docker-compose.yml "$@"
                        }
                        agenthub_compose up -d --wait --wait-timeout 180 api web
                        agenthub_compose exec -T api python -c "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8000/v1/agents', timeout=5).status == 200"
                        agenthub_compose exec -T web node -e "fetch('http://127.0.0.1:3000/v1/agents').then((r) => process.exit(r.ok ? 0 : 1))"
                        agenthub_compose ps
                    '''
                }
            }
        }
    }
}
