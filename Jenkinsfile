pipeline {
    agent { label 'agenthub-python' }
    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
        timeout(time: 15, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }
    triggers { pollSCM('H/5 * * * *') }
    stages {
        stage('Checkout') {
            steps {
                deleteDir()
                checkout scm
            }
        }
        stage('Dependencies') {
            steps {
                sh 'python3.12 -m venv .venv'
                sh '.venv/bin/python -m pip install --disable-pip-version-check -r requirements-dev.txt'
            }
        }
        stage('Lint') {
            steps {
                sh '.venv/bin/ruff check .'
                sh '.venv/bin/ruff format --check .'
            }
        }
        stage('Test') {
            steps {
                sh '.venv/bin/python -m pytest -q --junitxml=reports/pytest.xml'
            }
            post {
                always { junit 'reports/pytest.xml' }
            }
        }
    }
}
