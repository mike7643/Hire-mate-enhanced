package com.hiremate.company.api;

import com.hiremate.company.AreaLevels;
import com.hiremate.company.Importance;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 영역 비중은 세 영역 모두 있어야 한다. */
public record EvaluationSettingsRequest(@NotNull @Valid AreaLevels levels,
        @NotNull @Size(max = 100) List<@NotNull @Valid TalentImportanceItem> talents) {

    Map<String, Importance> importances() {
        Map<String, Importance> importances = new LinkedHashMap<>();
        talents.forEach(talent -> importances.put(talent.title(), talent.importance()));
        return importances;
    }

    public record TalentImportanceItem(@NotNull @Size(max = 200) String title, @NotNull Importance importance) {
    }
}
