FROM python:3.12-slim-trixie AS python
FROM jenkins/inbound-agent:jdk21 AS agent
COPY --from=python /usr/local/ /usr/local/
ENV PATH="/usr/local/bin:${PATH}"
RUN python -c "import ssl, venv, sqlite3, ctypes, xml.parsers.expat"

FROM jenkins/jenkins:2.580.3-jdk21 AS controller
RUN jenkins-plugin-cli --plugins git pipeline-model-definition workflow-job workflow-basic-steps workflow-durable-task-step junit
USER root
RUN install -d -o jenkins -m 0700 /run/agenthub
USER jenkins
COPY --chown=jenkins:jenkins bootstrap.groovy /usr/share/jenkins/ref/init.groovy.d/agenthub.groovy.override
