from src.services.lexical import Bm25Index, tokenize


def test_tokenize_drops_stopwords_and_plurals():
    assert tokenize("How are the changes to baselines controlled?") == [
        "change",
        "baseline",
        "controlled",
    ]
    assert tokenize("process studies") == ["process", "study"]


def test_rare_word_wins():
    docs = [
        "The project schedule and the project budget.",
        "Stakeholder: a group or individual with a stake in the project.",
        "Project reviews happen at every project phase.",
    ]
    hits = Bm25Index(docs).search("Who is a stakeholder of the project?", 3)
    assert hits[0][0] == 1
    assert hits[0][2] == 1.0


def test_coverage_counts_absent_words_at_full_weight():
    docs = ["The capital budget of the project.", "Mission cost and schedule."]
    hits = Bm25Index(docs).search("What is the capital of Australia?", 2)
    assert len(hits) == 1
    assert hits[0][2] < 0.5


def test_empty_index_and_empty_question():
    assert Bm25Index([]).search("anything", 5) == []
    assert Bm25Index(["text"]).search("what is the", 5) == []
