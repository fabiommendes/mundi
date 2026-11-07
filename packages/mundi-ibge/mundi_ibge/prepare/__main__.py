import click
from .census import Demography, Municipalities


@click.command()
@click.option('--summary', '-s', is_flag=True, help="Load geographical information about cities, states, etc.")
@click.option('--demography', '-d', is_flag=True, help="Load demography for all IBGE regions.")
def main(summary, demography):
    dbs = []
    if summary:
        dbs.append(Municipalities())
    if demography:
        dbs.append(Demography())

    for db in dbs:
        db.run()


if __name__ == '__main__':
    main()
