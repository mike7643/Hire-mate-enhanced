package com.hiremate.company;

import static org.assertj.core.api.Assertions.assertThat;

import com.hiremate.IntegrationTest;
import java.sql.Connection;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.UUID;
import javax.sql.DataSource;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.datasource.init.ScriptUtils;

class AreaLevelsMigrationTests extends IntegrationTest {

    private static final String MARKS = "\"talents\": {\"high\": [\"협업\"], \"low\": []}";

    @Autowired
    private DataSource dataSource;

    @ParameterizedTest(name = "{0}, {1}, {2} -> {3}, {4}, {5}")
    @CsvSource({
            // 예전 기본값은 새 기본값이 된다
            "50, 20, 30, HIGH, LOW, NORMAL",
            // 40부터 높음, 25부터 보통, 그 아래는 낮음이다
            "40, 25, 35, HIGH, NORMAL, NORMAL",
            "20, 45, 35, LOW, HIGH, NORMAL",
            // 0으로 꺼 둔 영역은 낮음이 된다
            "100, 0, 0, HIGH, LOW, LOW"
    })
    @DisplayName("회사 설정과 작성 중 공고의 퍼센트를 세 단계로 옮기고 나머지 값은 그대로 둔다")
    void movesPercentsToLevels(int qualification, int preference, int talent, String qualificationLevel,
            String preferenceLevel, String talentLevel) throws Exception {
        String percents = "{\"areas\": {\"qualification\": %d, \"preference\": %d, \"talent\": %d}, %s}"
                .formatted(qualification, preference, talent, MARKS);
        String levels = "{\"levels\": {\"qualification\": \"%s\", \"preference\": \"%s\", \"talent\": \"%s\"}, %s}"
                .formatted(qualificationLevel, preferenceLevel, talentLevel, MARKS);

        assertThat(migrated("companies", percents, null)).isEqualTo(normalized(levels));
        assertThat(migrated("job_postings", percents, null)).isEqualTo(normalized(levels));
    }

    @Test
    @DisplayName("게시한 공고의 퍼센트는 한 글자도 바꾸지 않는다")
    void keepsPublishedPercents() throws Exception {
        String percents = "{\"areas\": {\"qualification\": 45, \"preference\": 35, \"talent\": 20}, %s}"
                .formatted(MARKS);
        assertThat(migrated("job_postings", percents, "2026-12-20T00:00:00Z")).isEqualTo(normalized(percents));
    }

    @Test
    @DisplayName("비중을 정하지 않은 회사와 공고는 계속 정하지 않은 상태다")
    void keepsUnsetValues() throws Exception {
        assertThat(migrated("companies", null, null)).isNull();
        assertThat(migrated("job_postings", null, null)).isNull();
        assertThat(migrated("job_postings", "{\"areas\": null, %s}".formatted(MARKS), null))
                .isEqualTo(normalized("{%s}".formatted(MARKS)));
    }

    /** 옛 표에 값 하나를 넣고 V79를 돌린 뒤의 값. */
    private String migrated(String table, String value, String publishedAt) throws Exception {
        String schema = "area_levels_" + UUID.randomUUID().toString().replace("-", "");
        try (Connection connection = dataSource.getConnection();
                Statement sql = connection.createStatement()) {
            sql.execute("CREATE SCHEMA " + schema);
            try {
                sql.execute("SET search_path TO " + schema);
                sql.execute("CREATE TABLE companies (evaluation_weights jsonb)");
                sql.execute("CREATE TABLE job_postings (evaluation_weights jsonb, published_at timestamptz)");
                sql.execute("INSERT INTO %s (evaluation_weights) VALUES (%s)".formatted(table, quoted(value)));
                if (publishedAt != null) {
                    sql.execute("UPDATE job_postings SET published_at = " + quoted(publishedAt));
                }
                ScriptUtils.executeSqlScript(connection,
                        new ClassPathResource("db/migration/V79__area_weight_levels.sql"));
                return single(sql, "SELECT evaluation_weights::text FROM " + table);
            } finally {
                sql.execute("SET search_path TO public");
                sql.execute("DROP SCHEMA " + schema + " CASCADE");
            }
        }
    }

    private String normalized(String json) throws SQLException {
        try (Connection connection = dataSource.getConnection();
                Statement sql = connection.createStatement()) {
            return single(sql, "SELECT " + quoted(json) + "::jsonb::text");
        }
    }

    private static String single(Statement sql, String query) throws SQLException {
        try (ResultSet rows = sql.executeQuery(query)) {
            assertThat(rows.next()).isTrue();
            return rows.getString(1);
        }
    }

    private static String quoted(String value) {
        return value == null ? "NULL" : "'" + value + "'";
    }
}
