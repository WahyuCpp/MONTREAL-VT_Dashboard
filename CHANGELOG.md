# Changelog

Changes the project will be documented in this changelog.md

## [01/01/2027]
### Added
- Added monitoring services technical documentation in ./documentation/docs_monitoring
    - 01_system_overview.ipynb
    - 02_sensor_monitoring.ipynb
    - 03_data_acquisition.ipynb
    - 04_communication_monitoring.ipynb
    - 05_dashboard_monitoring.ipynb
    - 06_end_to_end_verification.ipynb
    - Modified monitoring_utils.py in ./docs_monitoring so it configured for technical documentation.

## [27/12/2026]
### Added
- Updated database schema and architecture
    - Moved and deleted MONTREAL_VT_reading_data.
    - Splitted MONTREAL_VT_reading_data to accelerometer_reading, monitoring_reading, and user_auth.
- Updated current and temperature trending
    - Updated SCT-013 sampling rate to 100 Hz.
    - Updated LM35 sampling rate 3s.
    - Updated current trending card update period to 1s. Window: 10s.
    - Updated temperature trending card update period to 5s. Window: 1min.

## [25/12/2026]
### Added
- Updated .gitignore
- Deleted cached files

## [23/12/2026]
### Added
- Changed machine learning pipeline and adding hyperparameters.
- Updated ML_Documentation.ipynb evaluation with decision tree structures and KNN PCA.

## [13/12/2026]
### Added 
- Added CHANGELOG.md to the root folder.
- Renamed the variable in severity.py, threshold plot in severity card in dashboard is changed.
- Added BACKLOG.md to the root folder.
- Implemented project metadata and automatic startup using pyproject.toml.

## [11/12/2026]
### Added
- Edited .gitignore list to ignore [link](./firmware/isps/main) folder
- Fixed the feature to connect the dashboard live acquistion system to ESP32-S3 via USB-C.
- Added several .ino scenarios in main.example

## [1/12/2026]
### Added
- Added machine learning for faults classfication documentation file in [link](.\documentation\docs_ml\ML_Technical_Documentation.ipynb)
- Added rule-based for faults classification documentation file in [link](./documentation/docs_rule_based/Rule_Based_Technical_Documentation.ipynb)

## [30/11/2026]
### Added
- Flagging logistic regression feature off.
- Fixed current trending and temperature trending not plotting.

## [29/10/2026]
### Added
- Separating advanced envelope analysis to detect bearing faults (80-500 Hz bandpass)

## [7/10/2026]
### Added
- Fixed data cleaning pipeline
- Updated file structure for a cleaner data structure.