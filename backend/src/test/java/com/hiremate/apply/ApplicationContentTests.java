package com.hiremate.apply;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class ApplicationContentTests {

    @Test
    void savedContentWithoutActivitiesReadsEmpty() throws Exception {
        ApplicationContent content = JsonMapper.builder().build().readValue(
                "{\"careers\":[],\"projects\":[],\"education\":[],\"certificates\":[],\"answers\":[]}",
                ApplicationContent.class);

        assertThat(content.activities()).isEmpty();
    }
}
