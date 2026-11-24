# Runtime-only image. Build/test the Spring Boot jar with the project's Gradle Wrapper.
# Build context contains app.jar and the tracked validation result summaries.
ARG JAVA_RUNTIME_IMAGE=eclipse-temurin:21.0.13_9-jre-jammy@sha256:f7031449f162393df65bb6337a5b91da32ea662eb4bb9c278d9007c6ea5c6142
FROM ${JAVA_RUNTIME_IMAGE}
WORKDIR /app
COPY --chown=10001:10001 app.jar /app/app.jar
COPY --chown=10001:10001 validation-results/ /app/validation-results/
ENV CELLSURE_VALIDATION_RESULTS_DIR=/app/validation-results
ENV JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=70.0 -Djava.io.tmpdir=/tmp"
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
