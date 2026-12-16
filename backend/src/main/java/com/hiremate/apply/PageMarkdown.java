package com.hiremate.apply;

import com.hiremate.apply.NormalizedDocument.Block;
import com.hiremate.apply.NormalizedDocument.ListItem;
import com.hiremate.apply.NormalizedDocument.Listing;
import com.hiremate.apply.NormalizedDocument.Paragraph;
import com.hiremate.apply.NormalizedDocument.Section;
import com.hiremate.apply.NormalizedDocument.Table;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.Predicate;
import java.util.function.Supplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 쪽 문서의 마크다운을 정제 문서 블록으로 나눈다. ai 서버 intake.documents가 쓰는 문법만 안다.
 *
 * <ul>
 * <li>{@code ##} 큰 제목, {@code ###} 소제목: 다음 같은 단계 제목까지를 담는 섹션
 * <li>{@code - } 목록, 들여쓴 {@code - }는 아래 항목, {@code 1. }은 번호를 글에 남긴 항목
 * <li>{@code | 칸 | 칸 |} 표. 둘째 줄이 구분선이면 첫 줄이 머리글이다
 * <li>{@code > **그림 설명**} 다음 인용 글: 그림 설명. '[포트폴리오 1쪽 그림 설명]'을 붙인 문단이 된다
 * </ul>
 *
 * 나머지는 문단이다. 지원자가 고친 글이라 문법에 맞지 않아도 버리지 않고 문단으로 둔다.
 */
final class PageMarkdown {

    private static final Pattern HEADING = Pattern.compile("^(#{1,6})\\s+(\\S.*)$");
    private static final Pattern ITEM = Pattern.compile("^(\\s*)(?:[-*•]\\s+|(?=\\d{1,2}\\.\\s))(\\S.*)$");
    private static final Pattern RULE = Pattern.compile("^\\|[\\s:|-]+$");
    private static final String FIGURE = "**그림 설명**";

    /** 제목이면 level이 1이나 2이고 block은 null이다. */
    private record Flat(int level, String title, Block block) {
    }

    private final List<Integer> page;
    private final String figureLabel;
    private final Supplier<String> blockIds;
    private final Supplier<String> itemIds;

    private PageMarkdown(String label, int number, Supplier<String> blockIds, Supplier<String> itemIds) {
        this.page = List.of(number);
        this.figureLabel = "[" + label + " " + number + "쪽 그림 설명] ";
        this.blockIds = blockIds;
        this.itemIds = itemIds;
    }

    /** 쪽 하나의 블록. 모두 그 쪽 번호를 갖는다. label은 그림 설명에 붙일 서류 이름이다. */
    static List<Block> blocks(String label, PageDocument.Page page, Supplier<String> blockIds,
            Supplier<String> itemIds) {
        PageMarkdown markdown = new PageMarkdown(label, page.number(), blockIds, itemIds);
        return markdown.nested(markdown.flat(page.text().lines().toList()));
    }

    private List<Block> nested(List<Flat> flats) {
        List<Block> blocks = new ArrayList<>();
        int at = 0;
        while (at < flats.size()) {
            Flat flat = flats.get(at);
            int end = at + 1;
            if (flat.level() == 0) {
                blocks.add(flat.block());
            } else {
                while (end < flats.size() && (flats.get(end).level() == 0 || flats.get(end).level() > flat.level())) {
                    end++;
                }
                blocks.add(new Section(blockIds.get(), page, flat.title(), nested(flats.subList(at + 1, end))));
            }
            at = end;
        }
        return blocks;
    }

    private List<Flat> flat(List<String> lines) {
        List<Flat> flats = new ArrayList<>();
        int at = 0;
        while (at < lines.size()) {
            String line = lines.get(at);
            Matcher heading = HEADING.matcher(line);
            if (line.isBlank()) {
                at++;
                continue;
            }
            if (heading.matches()) {
                flats.add(new Flat(heading.group(1).length() <= 2 ? 1 : 2, heading.group(2).strip(), null));
                at++;
                continue;
            }
            Predicate<String> same = kind(line);
            int end = at + 1;
            while (end < lines.size() && same.test(lines.get(end))) {
                end++;
            }
            Block block = block(lines.subList(at, end));
            if (block != null) {
                flats.add(new Flat(0, null, block));
            }
            at = end;
        }
        return flats;
    }

    private static Predicate<String> kind(String line) {
        for (Predicate<String> kind : List.<Predicate<String>>of(PageMarkdown::quoted, PageMarkdown::row,
                PageMarkdown::item)) {
            if (kind.test(line)) {
                return kind;
            }
        }
        return PageMarkdown::plain;
    }

    private static boolean quoted(String line) {
        return line.startsWith(">");
    }

    private static boolean row(String line) {
        return line.startsWith("|");
    }

    private static boolean item(String line) {
        return ITEM.matcher(line).matches();
    }

    private static boolean plain(String line) {
        return !line.isBlank() && !quoted(line) && !row(line) && !item(line) && !HEADING.matcher(line).matches();
    }

    private Block block(List<String> lines) {
        String first = lines.getFirst();
        if (quoted(first)) {
            return quote(lines);
        }
        if (row(first)) {
            return table(lines);
        }
        return item(first) ? listing(lines) : paragraph(String.join("\n", lines));
    }

    private Block paragraph(String text) {
        return text.isBlank() ? null : new Paragraph(blockIds.get(), page, text.strip());
    }

    private Block quote(List<String> lines) {
        String text = String.join("\n", lines.stream().map(line -> line.substring(1).strip()).toList()).strip();
        if (!text.startsWith(FIGURE)) {
            return paragraph(text);
        }
        String described = text.substring(FIGURE.length()).strip().replaceAll("\\s+", " ");
        return described.isEmpty() ? null : paragraph(figureLabel + described);
    }

    private Block listing(List<String> lines) {
        record Item(String text, List<String> children) {
        }

        List<Item> items = new ArrayList<>();
        for (String line : lines) {
            Matcher found = ITEM.matcher(line);
            if (!found.matches()) {
                continue;
            }
            String text = found.group(2).strip();
            if (found.group(1).length() >= 2 && !items.isEmpty()) {
                items.getLast().children().add(text);
            } else {
                items.add(new Item(text, new ArrayList<>()));
            }
        }
        return new Listing(blockIds.get(), page, items.stream()
                .map(item -> new ListItem(itemIds.get(), item.text(), page, item.children().stream()
                        .map(child -> new ListItem(itemIds.get(), child, page, List.of())).toList()))
                .toList());
    }

    private Block table(List<String> lines) {
        List<List<String>> rows = lines.stream().filter(line -> !RULE.matcher(line).matches())
                .map(PageMarkdown::cells).toList();
        if (rows.isEmpty()) {
            return null;
        }
        int width = rows.stream().mapToInt(List::size).max().orElse(0);
        List<List<String>> even = rows.stream().map(row -> {
            List<String> cells = new ArrayList<>(row);
            while (cells.size() < width) {
                cells.add("");
            }
            return List.copyOf(cells);
        }).toList();
        boolean headed = lines.size() > 1 && RULE.matcher(lines.get(1)).matches();
        return new Table(blockIds.get(), page, null, headed ? even.getFirst() : List.of(),
                headed ? even.subList(1, even.size()) : even, "inferred");
    }

    private static List<String> cells(String line) {
        String inner = line.strip().substring(1);
        if (inner.endsWith("|")) {
            inner = inner.substring(0, inner.length() - 1);
        }
        return Arrays.stream(inner.split("\\|", -1)).map(String::strip).toList();
    }
}
