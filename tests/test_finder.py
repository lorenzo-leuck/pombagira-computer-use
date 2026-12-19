from pombagira.finder import find


def test_find(tmp_path):
    (tmp_path / "Pictures/Trip").mkdir(parents=True)
    (tmp_path / "Pictures/beach.jpg").touch()
    (tmp_path / "Pictures/Beach House plan.pdf").touch()
    (tmp_path / "Documents/node_modules").mkdir(parents=True)
    (tmp_path / "Documents/node_modules/beach.js").touch()
    (tmp_path / ".secret beach").touch()
    (tmp_path / "Documents/Relatório Março.odt").touch()
    assert set(find("beach", tmp_path)) == {"~/Pictures/beach.jpg", "~/Pictures/Beach House plan.pdf"}
    assert "~/Pictures/beach.jpg" in find("beach photo", tmp_path)
    assert find("trip", tmp_path) == ["~/Pictures/Trip/"]
    assert find("relatorio marco", tmp_path) == ["~/Documents/Relatório Março.odt"]
    assert find("nothing", tmp_path) == [] and find("", tmp_path) == []
