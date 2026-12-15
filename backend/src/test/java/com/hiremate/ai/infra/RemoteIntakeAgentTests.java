package com.hiremate.ai.infra;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import com.hiremate.ai.application.ChatItem;
import com.hiremate.ai.application.ChatProgress;
import com.hiremate.ai.application.IntakeService;
import com.hiremate.ai.application.IntakeTurnResult;
import com.hiremate.job.JobQueue;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.mock.http.client.reactive.MockClientHttpRequest;
import org.springframework.web.reactive.function.client.ClientRequest;
import org.springframework.web.reactive.function.client.ClientResponse;
import org.springframework.web.reactive.function.client.ExchangeStrategies;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class RemoteIntakeAgentTests {

    private static final Path CONTRACT_DIR = Path.of("..", "contract");
    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    @Test
    @DisplayName("확인 대화는 매개변수 이름을 키로 /agents/intake/turn에 보내고, 읽기 기록의 파일 글을 texts로 함께 보낸다")
    void sendsTurnWithFileTexts() throws IOException {
        AtomicReference<ClientRequest> sent = new AtomicReference<>();
        String result = MAPPER.readTree(Files.readString(CONTRACT_DIR.resolve("IntakeTurnResult.json"))).toString();
        AiServerClient client = new AiServerClient(WebClient.builder().exchangeFunction(request -> {
            sent.set(request);
            return Mono.just(ClientResponse.create(HttpStatus.OK)
                    .header(HttpHeaders.CONTENT_TYPE, MediaType.TEXT_EVENT_STREAM_VALUE)
                    .body("event:done\ndata:" + result + "\n\n")
                    .build());
        }), "http://ai.test", Duration.ofSeconds(1), MAPPER);
        JsonNode sample = MAPPER.readTree(Files.readString(CONTRACT_DIR.resolve("IntakeTurnRequest.json")));
        IntakeService.Turn turn = MAPPER.treeToValue(sample, IntakeService.Turn.class);

        IntakeTurnResult reply = new RemoteIntakeAgent(client, mock(JobQueue.class)).turn(turn.session(),
                turn.posting(), turn.slots(), turn.answers(), turn.input(), turn.texts(), new ChatProgress() {
                    @Override
                    public void status(String text) {
                    }

                    @Override
                    public void item(ChatItem item) {
                    }
                });

        assertThat(sent.get().url()).hasToString("http://ai.test/agents/intake/turn");
        JsonNode body = MAPPER.readTree(bodyOf(sent.get()));
        assertThat(body.propertyNames()).containsExactlyInAnyOrder("session", "posting", "slots", "answers", "input",
                "texts");
        assertThat(body.path("texts")).isEqualTo(sample.path("texts"));
        assertThat(reply.reply()).isEqualTo("고쳤어요.");
    }

    private static String bodyOf(ClientRequest request) {
        MockClientHttpRequest written = new MockClientHttpRequest(HttpMethod.POST, URI.create("http://ai.test"));
        request.writeTo(written, ExchangeStrategies.withDefaults()).block();
        return written.getBodyAsString().block();
    }
}
