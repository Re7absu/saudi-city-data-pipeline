"""City data pipeline: weather and air-quality data for Saudi cities."""

import argparse

STEPS = ["all", "extract", "transform", "load"]


def main() -> None:
    """Entry point for the `city-data-pipeline-v0-1` command.

    Usage:
        city-data-pipeline-v0-1             # extract -> transform -> load
        city-data-pipeline-v0-1 extract     # only call the API and save raw JSON
        city-data-pipeline-v0-1 transform   # only clean/validate saved raw JSON
        city-data-pipeline-v0-1 load        # transform saved raw JSON and load it
    """
    parser = argparse.ArgumentParser(prog="city-data-pipeline-v0-1")
    parser.add_argument("step", nargs="?", default="all", choices=STEPS)
    step = parser.parse_args().step

    if step in ("all", "extract"):
        from city_data_pipeline_v0_1.pipeline.extract import main as run_extract

        run_extract()

    if step == "transform":
        from city_data_pipeline_v0_1.pipeline.transform import transform_data

        transform_data()

    if step in ("all", "load"):
        from city_data_pipeline_v0_1.pipeline.load import main as run_load

        run_load()
