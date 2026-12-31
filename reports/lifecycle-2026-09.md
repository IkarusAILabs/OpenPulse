# OpenPulse lifecycle coverage — 2026-09

> **Correction, 2026-12-31.** This edition wrongly said that active support had ended for React 19. OpenPulse misread `support: true` from endoflife.date, which means that active support continues (fixed in v0.25.0, [#409](https://github.com/IkarusAILabs/OpenPulse/pull/409)). Nothing else changed.

Checked 100 catalog projects live (endoflife.date + GitHub metadata, Change Analyst rules).

ACTION 57 · REVIEW 1 · OK 1 · NO-DATA 41

NO-DATA means absent from endoflife.date (full 478-product index checked) — an explicit gap, never a guessed answer. bitnami entries are distribution constructs, correctly N/A for lifecycle.

| project | status | detail |
|---|---|---|
| bitnami | NO-DATA | not on endoflife.date |
| bitnami-redis-stack | NO-DATA | not on endoflife.date |
| redis | ACTION | redis 7.0 is end-of-life; redis 6.0 is end-of-life; redis 5.0 is end-of-life |
| postgresql | ACTION | postgresql 13 is end-of-life; postgresql 12 is end-of-life; postgresql 11 is end-of-life |
| kafka | ACTION | apache-kafka 3.8 is end-of-life; apache-kafka 3.7 is end-of-life; apache-kafka 3.6 is end-of-life |
| keycloak | ACTION | keycloak 26.6 is end-of-life; keycloak 26.5 is end-of-life; keycloak 26.4 is end-of-life |
| nodejs | ACTION | nodejs 25 is end-of-life; nodejs 23 is end-of-life; nodejs 21 is end-of-life |
| openssl | ACTION | openssl 3.3 is end-of-life; openssl 3.2 is end-of-life; openssl 3.1 is end-of-life |
| prometheus | ACTION | prometheus 3.12 is end-of-life; prometheus 3.11 is end-of-life; prometheus 3.10 is end-of-life |
| grafana | ACTION | grafana 12.3 is end-of-life; grafana 12.2 is end-of-life; grafana 12.1 is end-of-life |
| kubernetes | ACTION | kubernetes 1.33 is end-of-life; kubernetes 1.32 is end-of-life; kubernetes 1.31 is end-of-life |
| helm | NO-DATA | not on endoflife.date |
| terraform | ACTION | terraform 1.14 is end-of-life; terraform 1.13 is end-of-life; terraform 1.12 is end-of-life |
| mysql | ACTION | mysql 9.6 is end-of-life; mysql 9.5 is end-of-life; mysql 9.4 is end-of-life |
| mongodb | ACTION | mongodb 8.2 is end-of-life; mongodb 8.1 is end-of-life; mongodb 7.3 is end-of-life |
| rabbitmq | ACTION | rabbitmq 4.2 is end-of-life; rabbitmq 4.1 is end-of-life; rabbitmq 4.0 is end-of-life |
| opentelemetry | NO-DATA | not on endoflife.date |
| django | ACTION | django 5.1 is end-of-life; django 5.0 is end-of-life; django 4.2 is end-of-life |
| fastapi | NO-DATA | not on endoflife.date |
| pytorch | NO-DATA | not on endoflife.date |
| langchain | NO-DATA | not on endoflife.date |
| spring-boot | ACTION | spring-boot 3.5 is end-of-life; spring-boot 3.4 is end-of-life; spring-boot 3.3 is end-of-life |
| nginx | ACTION | nginx 1.29 is end-of-life; nginx 1.28 is end-of-life; nginx 1.27 is end-of-life |
| etcd | ACTION | etcd 3.4 is end-of-life; etcd 3.3 is end-of-life; etcd 3.2 is end-of-life |
| vault | NO-DATA | not on endoflife.date |
| consul | ACTION | consul 1.20 is end-of-life; consul 1.19 is end-of-life; consul 1.18 is end-of-life |
| elasticsearch | ACTION | elasticsearch 9.3 is end-of-life; elasticsearch 9.2 is end-of-life; elasticsearch 9.1 is end-of-life |
| envoy | ACTION | envoy 1.35 is end-of-life; envoy 1.34 is end-of-life; envoy 1.33 is end-of-life |
| argocd | ACTION | argo-cd 3.2 is end-of-life; argo-cd 3.1 is end-of-life; argo-cd 3.0 is end-of-life |
| cert-manager | ACTION | cert-manager 1.19 is end-of-life; cert-manager 1.18 is end-of-life; cert-manager 1.17 is end-of-life |
| containerd | ACTION | containerd 2.1 is end-of-life; containerd 1.7 is end-of-life; containerd 1.6 is end-of-life |
| coredns | NO-DATA | not on endoflife.date |
| valkey | OK | all known cycles supported |
| memcached | ACTION | memcached 1.5 is end-of-life; memcached 1.4 is end-of-life |
| haproxy | ACTION | haproxy 3.1 is end-of-life; haproxy 2.9 is end-of-life; haproxy 2.7 is end-of-life |
| traefik | ACTION | traefik 3.6 is end-of-life; traefik 3.5 is end-of-life; traefik 3.4 is end-of-life |
| istio | ACTION | istio 1.28 is end-of-life; istio 1.27 is end-of-life; istio 1.26 is end-of-life |
| cilium | ACTION | cilium 1.17 is end-of-life; cilium 1.16 is end-of-life; cilium 1.15 is end-of-life |
| opa | NO-DATA | not on endoflife.date |
| kyverno | ACTION | kyverno 1.16 is end-of-life; kyverno 1.15 is end-of-life; kyverno 1.14 is end-of-life |
| falco | NO-DATA | not on endoflife.date |
| trivy | NO-DATA | not on endoflife.date |
| kustomize | NO-DATA | not on endoflife.date |
| linkerd | NO-DATA | not on endoflife.date |
| calico | ACTION | calico 3.30 is end-of-life; calico 3.29 is end-of-life; calico 3.28 is end-of-life |
| airflow | ACTION | apache-airflow 3.2 is end-of-life; apache-airflow 3.1 is end-of-life; apache-airflow 3.0 is end-of-l |
| spark | ACTION | apache-spark 3.4 is end-of-life; apache-spark 3.3 is end-of-life; apache-spark 3.2 is end-of-life |
| minio | NO-DATA | not on endoflife.date |
| celery | NO-DATA | not on endoflife.date |
| zookeeper | ACTION | zookeeper 3.7 is end-of-life; zookeeper 3.6 is end-of-life; zookeeper 3.5 is end-of-life |
| nats | NO-DATA | not on endoflife.date |
| clickhouse | ACTION | clickhouse 26.6 is end-of-life; clickhouse 26.5 is end-of-life; clickhouse 26.4 is end-of-life |
| loki | NO-DATA | not on endoflife.date |
| jaeger | ACTION | jaeger 1 is end-of-life |
| vitess | ACTION | vitess 22 is end-of-life; vitess 21 is end-of-life; vitess 20 is end-of-life |
| solr | ACTION | solr 8 is end-of-life; solr 7 is end-of-life; solr 6 is end-of-life |
| cassandra | ACTION | apache-cassandra 3.11 is end-of-life; apache-cassandra 3.0 is end-of-life |
| couchdb | ACTION | apache-couchdb 3.3 is end-of-life; apache-couchdb 3.2 is end-of-life |
| neo4j | ACTION | neo4j 2026.08 is end-of-life; neo4j 2026.07 is end-of-life; neo4j 2026.06 is end-of-life |
| influxdb | ACTION | influxdb 3.9 is end-of-life; influxdb 3.8 is end-of-life; influxdb 3.7 is end-of-life |
| cpython | ACTION | python 3.9 is end-of-life; python 3.8 is end-of-life; python 3.7 is end-of-life |
| php | ACTION | php 8.1 is end-of-life; php 8.0 is end-of-life; php 7.4 is end-of-life |
| ruby | ACTION | ruby 3.2 is end-of-life; ruby 3.1 is end-of-life; ruby 3.0 is end-of-life |
| go | ACTION | go 1.25 is end-of-life; go 1.24 is end-of-life; go 1.23 is end-of-life |
| rust | ACTION | rust 1.97 is end-of-life; rust 1.96 is end-of-life; rust 1.95 is end-of-life |
| maven | ACTION | apache-maven 3.8 is end-of-life; apache-maven 3.6 is end-of-life; apache-maven 3.5 is end-of-life |
| gradle | ACTION | gradle 7 is end-of-life; gradle 6 is end-of-life; gradle 5 is end-of-life |
| junit | NO-DATA | not on endoflife.date |
| ansible | ACTION | ansible 13 is end-of-life; ansible 12 is end-of-life; ansible 11 is end-of-life |
| k9s | NO-DATA | not on endoflife.date |
| react | REVIEW | react 18 ended active support; react 17 ended active support; react 16 ended active support |
| vue | ACTION | vue 3.4 is end-of-life; vue 3.3 is end-of-life; vue 2.7 is end-of-life |
| angular | ACTION | angular 19 is end-of-life; angular 18 is end-of-life; angular 17 is end-of-life |
| webpack | NO-DATA | not on endoflife.date |
| express | ACTION | express 3 is end-of-life; express 2 is end-of-life; express 1 is end-of-life |
| typescript | NO-DATA | not on endoflife.date |
| vite | NO-DATA | not on endoflife.date |
| nest | NO-DATA | not on endoflife.date |
| flask | NO-DATA | not on endoflife.date |
| requests | NO-DATA | not on endoflife.date |
| numpy | ACTION | numpy 2.1 is end-of-life; numpy 2.0 is end-of-life; numpy 1.26 is end-of-life |
| pandas | NO-DATA | not on endoflife.date |
| transformers | NO-DATA | not on endoflife.date |
| tensorflow | NO-DATA | not on endoflife.date |
| ollama | NO-DATA | not on endoflife.date |
| qdrant | NO-DATA | not on endoflife.date |
| pytest | NO-DATA | not on endoflife.date |
| cosign | NO-DATA | not on endoflife.date |
| flux | ACTION | flux 2.6 is end-of-life; flux 2.5 is end-of-life; flux 2.4 is end-of-life |
| jenkins | ACTION | jenkins 2.555 is end-of-life; jenkins 2.541 is end-of-life; jenkins 2.528 is end-of-life |
| crossplane | NO-DATA | not on endoflife.date |
| pulsar | ACTION | apache-pulsar 4.2 is end-of-life; apache-pulsar 4.1 is end-of-life; apache-pulsar 3.3 is end-of-life |
| redpanda | NO-DATA | not on endoflife.date |
| mariadb | ACTION | mariadb 12.2 is end-of-life; mariadb 12.1 is end-of-life; mariadb 12.0 is end-of-life |
| cockroach | NO-DATA | not on endoflife.date |
| tidb | NO-DATA | not on endoflife.date |
| timescaledb | NO-DATA | not on endoflife.date |
| crio | NO-DATA | not on endoflife.date |
| buildkit | NO-DATA | not on endoflife.date |
| itext | NO-DATA | not on endoflife.date |

## Notes

- endoflife slug overrides (kafka, airflow, spark, argocd, cassandra, couchdb) verified live against the API before cataloging.
- minio/minio archived flag verified live against the GitHub API.
- First sightings are baselines; only diffs become findings (see `openpulse observe`).
