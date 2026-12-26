pipeline {
    agent { label 'built-in' }

    environment {
        // Nginx Proxy Manager gọi agenthub-web-1:3000 và agenthub-api-1:8000 qua Docker.
        WEB_BIND_HOST = '127.0.0.1'
        WEB_PORT = '42731'
        API_BIND_HOST = '127.0.0.1'
        API_PORT = '42732'
        POSTGRES_PORT = '42733'
        PROXY_NETWORK = 'agenthub_proxy'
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
                        npm_container="${NPM_CONTAINER:-nginx-proxy-manager}"
                        docker network inspect "$PROXY_NETWORK" >/dev/null 2>&1 || docker network create "$PROXY_NETWORK"
                        connect_proxy_network() {
                            if ! docker network inspect -f '{{range .Containers}}{{println .Name}}{{end}}' "$PROXY_NETWORK" | grep -Fxq -- "$1"; then
                                docker network connect "$PROXY_NETWORK" "$1"
                            fi
                        }

                        # Chỉ nối proxy, web và API vào mạng riêng. Kiểm tra lại sau mỗi lần tạo container.
                        if docker container inspect "$npm_container" >/dev/null 2>&1; then
                            connect_proxy_network "$npm_container"
                        else
                            echo "Không tìm thấy $npm_container. Đặt NPM_CONTAINER trong Jenkins hoặc nối Nginx Proxy Manager vào $PROXY_NETWORK thủ công." >&2
                        fi
                        agenthub_compose up -d --wait --wait-timeout 180 api web

                        # Kiểm tra DNS và HTTP từ mạng proxy, kể cả đường dẫn API qua Next.js.
                        verify_proxy_target() {
                            container=$(docker container inspect -f '{{.Name}}' "$(agenthub_compose ps -q "$1")")
                            target="${container#/}:$2"
                            connect_proxy_network "${container#/}"
                            echo "Nginx Proxy Manager ($1): http://$target"
                            probe='import sys, urllib.request; assert urllib.request.urlopen(sys.argv[1], timeout=5).status == 200'
                            docker run --rm --network "$PROXY_NETWORK" agenthub-api:local python -c "$probe" "http://$target/v1/agents"
                        }
                        verify_proxy_target api 8000
                        verify_proxy_target web 3000
                        agenthub_compose ps
                    '''
                }
            }
        }
    }
}
