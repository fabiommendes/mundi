import warnings

from invoke import task


@task
def scrap(ctx):
    ctx.run("python -m factbook.scrapper book")


@task
def test(ctx):
    ctx.run("black --check .")
    ctx.run("pycodestyle")
    ctx.run("coverage run -m pytest")
    ctx.run("coverage report --show-missing")
