# InfraScope requirements

## Purpose

Track the assignment requirements, their implementation status

and the evidence needed to verify them.

## Status definitions

- Pending: implementation has not started.

- Partial: some required components exist.

- Implemented: the required behaviour exists but still needs verification.

- Verified: the acceptance checks have passed and evidence is recorded.

## Requirement matrix

| ID | Requirement | Current status | Acceptance check |
|---|---|---|---|
| R01 | Identify and collect relevant data sources. | Partial. Source datasets and download scripts exist; provenance, licences, coverage and recovery instructions still need to be consolidated. | Check that each selected source has a documented origin, retrieval date, licence, geographic and temporal coverage, and a reproducible retrieval or recovery procedure. |
| R02 | Design ETL processes to integrate heterogeneous data. | Partial. `run_pipeline.py` connects processing steps and `src/etl.py` integrates selected indicators; additional indicators and end-to-end verification remain pending. | Run the pipeline with documented inputs and verify that the integrated output preserves municipality keys, avoids duplicate rows and records missing or unmatched data. |
| R03 | Clean, transform and validate the collected data. | Partial. Cleaning scripts and validation tests exist; verification of the complete selected dataset remains pending. | Run the relevant checks for keys, types, units, duplicates, missing values and valid ranges. Confirm that invalid records are reported and that the resulting datasets follow the agreed formats. |
| R04 | Design a Data Lake and a Data Warehouse. | Partial. Lake processing exists; `src/warehouse.py` is empty in the reviewed version. | Rebuild the Lake and Warehouse, verify that a SQL query matches its source data, and confirm that repeated loading does not duplicate records. |
| R05 | Perform exploratory data analysis. | Pending. No exploratory analysis module or completed analysis report was identified in the reviewed repository. | Generate reproducible summaries and plots showing missing values, distributions and unusual observations, and document the findings. |
| R06 | Analyse relationships between territorial variables and CPD viability. | Pending. The relationships and their interpretation still need to be evaluated. | Generate selected correlation measures and scatter plots, record the observations used, and explain the findings and limitations. |
| R07 | Build and evaluate Machine Learning models for a documented prediction target. | Pending. `src/modelos.py` is empty in the reviewed version. | Train a simple baseline and candidate models using separate training and evaluation data. Compare their metrics and document the selected model and its limitations. |
| R08 | Simulate CPD scenarios and estimate resource impact, operating costs and investment returns. | Pending. `src/simulador.py` is empty in the reviewed version. | Run a scenario with known inputs and compare consumption, costs and returns against independent calculations. Invalid inputs and unavailable territorial data must produce clear messages. |
| R09 | Provide an interactive dashboard for comparing CPD locations. | Pending. `src/dashboard.py` is empty in the reviewed version. | Open the application, configure a valid scenario, compare municipalities and verify that displayed and exported results match. Invalid inputs must produce clear messages. |
| R10 | Forecast the evolution of relevant variables using time-series models. | Pending. Forecasting and its evaluation are not implemented in the reviewed version. | Compare forecasts with a simple baseline using chronological training and evaluation periods. Produce a ten-year electricity-demand projection and document forecast errors, uncertainty and limitations. |

## CPD inputs

The simulator must cover the CPD inputs listed in the assignment.

The following table tracks their validation and intended use.

Specific limits and calculation rules require team review.

| ID | Input | Unit or format | Validation | Intended use |
|---|---|---|---|---|
| IN01 | Built area | m² | Positive value. | Describe the required building area and assess land requirements where suitable data exists. |
| IN02 | Technical rooms | Integer | Positive whole number. | Describe the CPD layout. |
| IN03 | Racks | Integer | Positive whole number. | Describe equipment capacity. |
| IN04 | Servers | Integer | Positive whole number. | Describe equipment capacity. |
| IN05 | Installed IT power | MW | Positive value. | Calculate IT energy consumption using utilisation and operating hours. |
| IN06 | Storage capacity | PB | Non-negative value. | Describe the scenario's storage capacity. |
| IN07 | Processing capacity | TFLOPS | Non-negative value. | Describe the scenario's processing capacity. |
| IN08 | Redundancy level | Tier I–IV | One of the four supported levels. | Record the scenario's redundancy requirement. Its effect on costs and infrastructure remains to be defined. |
| IN09 | Expected annual energy consumption | MWh/year | Non-negative value. Check consistency with the calculated consumption and document which value takes precedence. | Describe or check the expected facility consumption. |
| IN10 | Maximum power demand | MW | Positive value. Check consistency with the scenario's operating assumptions. | Compare peak demand with available connection evidence. |
| IN11 | Power Usage Effectiveness (PUE) | Ratio | Value greater than or equal to 1. | Calculate total facility energy from IT energy. |
| IN12 | Required renewable energy share | % | Value between 0 and 100. | Record the renewable supply requirement and assess it where compatible evidence exists. |
| IN13 | Own photovoltaic capacity | MW | Non-negative value. | Estimate solar generation using documented yield assumptions. |
| IN14 | Own wind capacity | MW | Non-negative value. | Estimate wind generation using documented yield assumptions. |
| IN15 | Expected cooling-water consumption | L/day | Non-negative value. Check consistency with the WUE-based calculation and document which value takes precedence. | Describe or check the expected daily cooling-water consumption. |
| IN16 | Cooling type | Air, evaporative, adiabatic or liquid immersion | Select a supported cooling type. | Select the documented cooling assumptions used by the simulator. |
| IN17 | Water Usage Effectiveness (WUE) | L/kWh of IT energy | Non-negative value. Confirm that the source uses the same energy basis. | Calculate cooling-water consumption from IT energy. |
| IN18 | Expected average traffic | Gbps | Non-negative value, no greater than peak traffic. | Record the scenario's average connectivity demand. |
| IN19 | Expected peak traffic | Gbps | Positive value, no lower than average traffic. | Record the maximum connectivity demand. |
| IN20 | Required network operators | Integer | Positive whole number. | Assess the operator-diversity requirement where suitable evidence exists. |
| IN21 | Maximum acceptable latency | ms | Positive value. | Record the latency requirement and assess it where compatible measurements exist. |
| IN22 | Initial investment | EUR | Positive value. | Define the initial cash outflow and check budget consistency with the proposed CPD. |
| IN23 | Expected operating costs | EUR/year | Non-negative value. Check consistency with calculated costs and document which value takes precedence. | Describe or check the expected annual operating costs. |
| IN24 | Expected useful life | Years | Positive whole number. | Define the scenario's useful life. Document its relationship with the evaluation period. |
| IN25 | Required staff | People | Non-negative whole number. | Estimate staffing costs using documented employment-cost assumptions. |

## Functional questions

| ID | Question | Expected output | Acceptance check |
|---|---|---|---|
| F01 | Which municipalities are most suitable for the CPD? | An ordered comparison with viability scores, dimension breakdowns and data-quality warnings. | Verify that the ranking follows the selected criteria and that the map, details and export show consistent results. |
| F02 | What impact would the CPD have on local resources? | Estimated additional energy and water consumption, with relative impact where compatible territorial data exists. | Compare consumption with an independently calculated example. Missing or zero territorial denominators must produce an explicit unavailable result. |
| F03 | Is sufficient electricity supply available? | A conditional assessment using CPD power requirements and dated connection-capacity evidence. | Check compatible units, network scope and source dates. Unknown connection capacity must remain explicitly unknown. |
| F04 | Is there water-related risk? | An assessment using available water indicators, cooling requirements and documented limitations. | Compare scenarios with different water requirements and verify that missing supply evidence remains visible. |
| F05 | How will electricity demand evolve over the next ten years? | A dated demand projection with its geographic scope, evaluation results and uncertainty. | Compare predictions with held-out historical observations and verify that the future projection covers ten years from its stated forecast origin. |
| F06 | What operating costs are expected? | A cost breakdown for electricity, water, staff and maintenance, with assumptions and units. | Compare a scenario with independently calculated costs and verify that the breakdown adds up to the reported total. |
| F07 | What investment return is estimated? | Cash flows, ROI and payback, plus NPV and IRR where meaningful, with the evaluation period and assumptions. | Check a known cash-flow example and report cases where the investment is not recovered or an indicator is undefined. |
| F08 | Which areas present lower regulatory or environmental risk? | A comparison of available environmental and land-use indicators, with their spatial scope and unresolved checks. | Verify indicators against known examples and preserve missing-data warnings. Distinguish territorial screening from parcel-specific planning approval. |

## Deliverables

| ID | Deliverable | Acceptance check |
|---|---|---|
| D01 | Project specification. | Describes the scope, functional and non-functional requirements, assumptions and acceptance criteria. |
| D02 | Data-source report. | Identifies each source, retrieval date, licence, coverage and relevant limitations. |
| D03 | Dashboard report. | Explains the available views, controls and decision-making workflow using the implemented application. |
| D04 | Data-analysis report. | Presents reproducible analysis, findings and limitations linked to the reviewed datasets. |
| D05 | Data-visualisation report. | Justifies the selected charts and includes readable figures with sources, units and periods. |
| D06 | Data management and storage documentation. | Describes the implemented Lake, Warehouse, schemas, data flow and recovery procedure. |
| D07 | Functional prototype and version-controlled source code. | Supports the agreed acceptance scenarios and includes comments or docstrings for the main functions. |
| D08 | Functional demonstration video. | Is accessible and demonstrates several relevant test cases using an identified project version. |
| D09 | Installation and deployment manual. | Allows another teammate to reproduce setup and run the application using documented resources. |
| D10 | End-user manual. | Explains scenario configuration, views, result interpretation, exports and limitations. |

## Territorial variables

The following groups come from the assignment. Each selected variable

must be linked to a source, unit, period, geographic scope and quality status.

Unavailable data and proposed approximations require explicit documentation.

| ID | Group | Variables | Verification |
|---|---|---|---|
| T01 | Demographics | Population, population density, demographic trends, ageing rate, unemployment rate and education level. | Check definitions, units, reference periods and municipality codes. Identify estimates and differences in geographic coverage. |
| T02 | Energy | Available electricity generation, municipal electricity consumption, grid capacity, nearby substations, transmission capacity and renewable energy share. | Preserve source dates and network scope. Distinguish measured consumption from estimates, and available connection evidence from physical proximity to infrastructure. |
| T03 | Water | Water availability, municipal water consumption, nearby reservoirs, water stress, historical droughts and water quality. | Check units, periods and geographic scope. Document how reservoirs or river basins are linked to municipalities, and identify missing evidence about actual local supply. |
| T04 | Climate | Annual mean temperature, historical maximum temperature, relative humidity, extreme-heat days and average wind speed. | Record the weather station, observation period, units, missing observations and method used to associate station data with each municipality. |
| T05 | Telecommunications | Fibre coverage, backbone networks, Internet exchange points, distance to major network nodes and 5G coverage. | Check source dates, geographic coverage and distance methods. Document whether the evidence supports residential coverage, industrial connectivity or only infrastructure proximity. |
| T06 | Transport and logistics | Distance to motorways, ports and airports, and logistical accessibility. | Record the reference location and distance method. Identify whether distances are straight-line or route-based, and document missing infrastructure coverage. |
| T07 | Land | Industrial land prices, plot availability, planning classification, flood risk and seismic risk. | Record the spatial scope and source date. Distinguish municipal indicators from parcel-specific evidence, and identify unavailable information about availability or permitted uses. |
| T08 | Socioeconomic impact | Jobs created, induced investment, municipal GDP and business attraction. | Distinguish observed territorial data from estimated CPD impacts. Document calculation methods, units, periods and assumptions. |
| T09 | Environmental impact | Additional local energy and water consumption, carbon footprint, indirect emissions and land occupation. | Check units, geographic scope and calculation boundaries. Document emissions factors and avoid counting the same consumption or emissions twice. |

## Proposed non-functional requirements

These are proposed acceptance conditions for team review.

They support the assignment deliverables and must not be presented

as additional requirements explicitly imposed by the teacher.

| ID | Requirement | Acceptance check |
|---|---|---|
| NF01 | Reproducible installation. | Another teammate installs and runs the application using the manual and documented resources. |
| NF02 | Traceable results. | A result can be linked to its inputs, data version, configuration and relevant model version. |
| NF03 | Clear error handling. | Invalid inputs and missing required resources produce useful messages and an identifiable failure state. |
| NF04 | Consistent results across views. | The map, ranking, detail views and export refer to the same scenario and show matching values. |
| NF05 | Maintainable implementation. | Main functions have documented responsibilities, relevant tests and comments or docstrings. |
| NF06 | Safe handling of credentials. | Required credentials are documented through examples and remain absent from tracked files and delivery evidence. |

## Decisions pending review

| ID | Decision | Who should review it |
|---|---|---|
| Q01 | Agree on the viability dimensions, weights, priority profiles and colour thresholds. | Team. |
| Q02 | Define which missing indicators prevent an assessment and which may use a documented estimate. | Team. Confirm with the teacher if this limits assignment coverage. |
| Q03 | Confirm the ML prediction target and whether the available records support meaningful evaluation. | Team. |
| Q04 | Define which input takes precedence when expected consumption or costs differ from calculated values. | Team. |
| Q05 | Agree on revenue, occupancy, discount-rate and inflation assumptions, and the relationship between useful life and evaluation period. | Team. |
| Q06 | Define the geographic precision of recommendations and how to communicate unresolved parcel, planning and supply checks. | Team. Confirm with the teacher if the proposed precision is insufficient. |
| Q07 | Confirm the submission deadline, required formats, delivery channel and video or defence duration. | Teacher or official course instructions. |

## Review

Draft for team review.

- [ ] Check the document against the assignment and rubric.

- [ ] Confirm implementation statuses against the reviewed code.

- [ ] Review proposed validation rules and non-functional requirements.

- [ ] Resolve or explicitly retain the pending decisions.

- [ ] Record the reviewed commit, review date and team agreement.