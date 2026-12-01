from app.modules.resume_builder.requirements.directory import Directory
from tests.resume_builder.test_services import requirement_form


def test_other_modules_read_requirements_through_the_directory(run):
    async def scenario(s):
        made = await s.requirements.create("admin", requirement_form())
        directory = Directory(s.repository)
        listed, one = await directory.list(), await directory.find(made.id)
        await s.requirements.delete("admin", made.id)
        return made, listed, one, await directory.find(made.id)

    made, listed, one, gone = run(scenario)
    assert listed == [one] and gone is None
    assert (one.id, one.title, one.pass_score) == (made.id, made.title, made.pass_score)
    assert one.must_have == tuple(made.must_have)
