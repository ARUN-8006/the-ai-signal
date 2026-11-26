from difflib import SequenceMatcher

import pytest

from ai_signal.entity_resolution import (
    AMBIGUITY_MARGIN,
    FUZZY_THRESHOLD,
    EntityResolver,
    Resolution,
    normalize_name,
)
from ai_signal.storage import Store


@pytest.fixture
async def store(tmp_path):
    instance = Store(tmp_path / "test_entity.db")
    await instance.init()
    return instance


def test_exact_normalized_match():
    resolver = EntityResolver()

    result = resolver.resolve("Open AI, Inc.")

    assert result.canonical_name == "OpenAI"
    assert result.method == "exact_normalized"
    assert result.confidence == 1.0


def test_unknown_entity_is_unmatched():
    resolver = EntityResolver()

    result = resolver.resolve("Unknown Research Laboratory")

    assert result.method == "unmatched"
    assert result.canonical_name == "Unknown Research Laboratory"
    assert result.confidence == 0.0


def test_empty_name_rejected():
    with pytest.raises(ValueError):
        EntityResolver().resolve("   ")


def test_non_string_name_rejected():
    with pytest.raises(TypeError):
        EntityResolver().resolve(None)


@pytest.mark.parametrize("names", [
    [],
    ["OpenAI", "Open AI"],
    ["OpenAI", "OPENAI"],
    ["   "],
    [""],
    [None],
    ["!!!"],
])
def test_invalid_canonical_names_rejected(names):
    with pytest.raises(ValueError):
        EntityResolver(names)


def test_non_list_canonical_names_rejected():
    with pytest.raises(ValueError):
        EntityResolver("OpenAI")


def test_non_string_normalize_name_rejected():
    with pytest.raises(TypeError):
        normalize_name(None)


def test_fuzzy_candidate_requires_review():
    canonical = "OpenAIInternationalResearchLaboratory"
    raw = "OpenAlInternationalResearchLaboratory"

    resolver = EntityResolver([canonical])
    result = resolver.resolve(raw)

    actual_score = SequenceMatcher(
        None,
        normalize_name(raw),
        normalize_name(canonical),
    ).ratio()

    assert actual_score >= FUZZY_THRESHOLD
    assert result.method == "fuzzy_review_required"
    assert result.canonical_name == canonical
    assert result.confidence == pytest.approx(actual_score)
    assert result.candidates == (canonical,)


def test_ambiguous_candidates_are_genuinely_close():
    canonical_names = [
        "OpenAIInternationalResearchLaboratory",
        "OpenAIInternationalResearchLaboratorX",
    ]
    raw = "OpenAlInternationalResearchLaborator"

    resolver = EntityResolver(canonical_names)
    result = resolver.resolve(raw)

    scores = [
        SequenceMatcher(
            None,
            normalize_name(raw),
            normalize_name(name),
        ).ratio()
        for name in canonical_names
    ]

    assert all(score >= FUZZY_THRESHOLD for score in scores)
    assert max(scores) - min(scores) <= AMBIGUITY_MARGIN

    assert result.method == "ambiguous_review"
    assert result.canonical_name == raw
    assert set(result.candidates) == set(canonical_names)


@pytest.mark.asyncio
async def test_exact_mapping_is_stored(store):
    result = Resolution(
        raw_name="Open AI, Inc.",
        canonical_name="OpenAI",
        method="exact_normalized",
        confidence=1.0,
    )

    await store.add_mapping(result)

    mappings = await store.mappings()

    assert len(mappings) == 1
    assert mappings[0]["raw_name"] == "Open AI, Inc."
    assert mappings[0]["canonical_name"] == "OpenAI"
    assert mappings[0]["method"] == "exact_normalized"
    assert mappings[0]["confidence"] == 1.0


@pytest.mark.asyncio
async def test_fuzzy_mapping_rejected_without_approval(store):
    result = Resolution(
        raw_name="OpenAlInternationalResearchLaboratory",
        canonical_name="OpenAIInternationalResearchLaboratory",
        method="fuzzy_review_required",
        confidence=0.97,
    )

    with pytest.raises(PermissionError):
        await store.add_mapping(result)

    assert await store.mappings() == []


@pytest.mark.asyncio
async def test_fuzzy_mapping_requires_boolean_true(store):
    result = Resolution(
        raw_name="OpenAlInternationalResearchLaboratory",
        canonical_name="OpenAIInternationalResearchLaboratory",
        method="fuzzy_review_required",
        confidence=0.97,
    )

    for invalid_approval in (1, "true", "yes", [], {}):
        with pytest.raises(PermissionError):
            await store.add_mapping(
                result,
                approved=invalid_approval,
            )

    assert await store.mappings() == []


@pytest.mark.asyncio
async def test_approved_fuzzy_mapping_is_logged(store):
    result = Resolution(
        raw_name="OpenAlInternationalResearchLaboratory",
        canonical_name="OpenAIInternationalResearchLaboratory",
        method="fuzzy_review_required",
        confidence=0.97,
    )

    await store.add_mapping(result, approved=True)

    mappings = await store.mappings()

    assert len(mappings) == 1
    assert mappings[0]["method"] == "fuzzy_approved"
    assert mappings[0]["confidence"] == 0.97


@pytest.mark.asyncio
async def test_ambiguous_mapping_cannot_be_stored(store):
    result = Resolution(
        raw_name="OpenAlInternationalResearchLaborator",
        canonical_name="OpenAlInternationalResearchLaborator",
        method="ambiguous_review",
        confidence=0.96,
        candidates=(
            "OpenAIInternationalResearchLaboratory",
            "OpenAIInternationalResearchLaboratorX",
        ),
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result, approved=True)

    assert await store.mappings() == []


@pytest.mark.asyncio
async def test_unmatched_mapping_cannot_be_stored(store):
    result = Resolution(
        raw_name="Unknown Research Laboratory",
        canonical_name="Unknown Research Laboratory",
        method="unmatched",
        confidence=0.0,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result, approved=True)

    assert await store.mappings() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("confidence", [
    -0.01,
    1.01,
    float("nan"),
    float("inf"),
    float("-inf"),
    True,
    "0.97",
    None,
])
async def test_invalid_confidence_rejected(store, confidence):
    result = Resolution(
        raw_name="OpenAI",
        canonical_name="OpenAI",
        method="exact_normalized",
        confidence=confidence,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result)

    assert await store.mappings() == []


@pytest.mark.asyncio
async def test_exact_mapping_requires_confidence_one(store):
    result = Resolution(
        raw_name="OpenAI",
        canonical_name="OpenAI",
        method="exact_normalized",
        confidence=0.99,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result)


@pytest.mark.asyncio
async def test_fuzzy_mapping_below_threshold_rejected(store):
    result = Resolution(
        raw_name="OpenAI",
        canonical_name="OpenAI",
        method="fuzzy_review_required",
        confidence=0.93,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result, approved=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw_name,canonical_name",
    [
        ("", "OpenAI"),
        ("   ", "OpenAI"),
        ("OpenAI", ""),
        ("OpenAI", "   "),
        (None, "OpenAI"),
        ("OpenAI", None),
    ],
)
async def test_invalid_mapping_names_rejected(
    store,
    raw_name,
    canonical_name,
):
    result = Resolution(
        raw_name=raw_name,
        canonical_name=canonical_name,
        method="exact_normalized",
        confidence=1.0,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result)


@pytest.mark.asyncio
async def test_unknown_mapping_method_rejected(store):
    result = Resolution(
        raw_name="OpenAI",
        canonical_name="OpenAI",
        method="automatic_fuzzy_confirmation",
        confidence=1.0,
    )

    with pytest.raises(ValueError):
        await store.add_mapping(result)


@pytest.mark.asyncio
async def test_mapping_does_not_modify_existing_records(store):
    inserted = await store.add_record(
        record_type="STARTUP",
        source_name="test_source",
        source_url="https://example.com/openai",
        payload={"name": "OpenAI"},
    )

    assert inserted is True

    exact = Resolution(
        raw_name="Open AI",
        canonical_name="OpenAI",
        method="exact_normalized",
        confidence=1.0,
    )

    await store.add_mapping(exact)

    rows = await store.rows("STARTUP")

    assert len(rows) == 1
    assert rows[0]["payload_json"] == '{"name": "OpenAI"}'
    assert len(await store.mappings()) == 1


@pytest.mark.asyncio
async def test_fuzzy_candidates_are_never_auto_confirmed(store):
    resolver = EntityResolver([
        "OpenAIInternationalResearchLaboratory",
    ])

    result = resolver.resolve(
        "OpenAlInternationalResearchLaboratory"
    )

    assert result.method == "fuzzy_review_required"

    with pytest.raises(PermissionError):
        await store.add_mapping(result)

    assert await store.mappings() == []
