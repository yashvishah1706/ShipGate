package com.shipgate.gateway;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.Collection;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import org.apache.kafka.common.TopicPartition;
import org.springframework.boot.actuate.health.Health;
import org.springframework.boot.actuate.health.HealthIndicator;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.listener.ConsumerSeekAware;
import org.springframework.stereotype.Component;

/**
 * Correlates decisions coming back on the decisions topic with requests that
 * are waiting for them, by idempotency key.
 *
 * Every gateway instance reads every decision (each instance should run with its
 * own consumer group). That is simple and correct for a handful of instances;
 * past that, a per-instance reply topic is the usual change.
 */
@Component("decisionListener")
public class DecisionWaiter implements ConsumerSeekAware, HealthIndicator {
    // The listener reads from the end of the decisions topic, so a request sent
    // before it has its partitions would never see its answer and would fail
    // closed. Health stays DOWN until then; a load balancer sends no traffic.
    // (The first end-to-end run, before this, failed 98 of its first requests closed.)
    private final AtomicBoolean assigned = new AtomicBoolean(false);
    private final ConcurrentHashMap<String, CompletableFuture<JsonNode>> pending = new ConcurrentHashMap<>();
    private final ObjectMapper json;

    public DecisionWaiter(ObjectMapper json) {
        this.json = json;
    }

    @Override
    public void onPartitionsAssigned(Map<TopicPartition, Long> assignments, ConsumerSeekCallback callback) {
        if (!assignments.isEmpty()) assigned.set(true);
    }

    @Override
    public void onPartitionsRevoked(Collection<TopicPartition> partitions) {
        assigned.set(false);
    }

    @Override
    public Health health() {
        return assigned.get() ? Health.up().build()
                : Health.down().withDetail("reason", "decisions listener has no partitions yet").build();
    }

    public CompletableFuture<JsonNode> register(String key) {
        return pending.computeIfAbsent(key, k -> new CompletableFuture<>());
    }

    public void forget(String key) {
        pending.remove(key);
    }

    public int waiting() {
        return pending.size();
    }

    @KafkaListener(topics = "${shipgate.topics.decisions}")
    public void onDecision(String payload) throws Exception {
        JsonNode d = json.readTree(payload);
        String key = d.path("idempotency_key").asText(null);
        if (key == null) return;
        CompletableFuture<JsonNode> f = pending.remove(key);
        if (f != null) f.complete(d);
    }
}
