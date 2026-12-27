# MONTREAL-VT

**An IoT system using integrated sensor system to continuously monitor and classify faults on induction motor
using Rule-Based Method based on ISO 20816 and ISO 13373, and Machine Learning method by implementing
KNN and Decision Tree**

## Project Overview

This project aims to develop an integrated motor condition monitoring system capable of acquiring sensor measurements, processing operational data, identifying motor fault conditions, and estimating future degradation trends.

The system combines **embedded firmware, signal processing, relational database management, exploratory data analysis (EDA), supervised machine learning, and web-based visualization**.

Four machine learning approach are planned to be implemented on this project:

- **Decision Tree:** Faults classification
- **K-Nearest Neighbors (KNN):** Faults classification
- **Linear Regression:** Models historical condition indicators to estimate degradation trends and remaining useful life.

The project is currently **under active development**. 


## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Embedded Firmware | C, C++, Arduino (`.ino`) | Firmware initialization, sensor data acquisition, system protection and logic |
| Development Environment | Arduino IDE | Firmware development and deployment |
| Database | MySQL | Structured storage of sensor measurements |
| Data Processing | Python, Pandas, NumPy | Data cleaning and feature preparation |
| Data Visualization | Matplotlib, Seaborn | Exploratory data analysis |
| Machine Learning Classification | Scikit-learn | KNN, Decision Tree |
| Machine Learning Prediction | Scikit-learn | Linear Regression
| Frontend | JavaScript, HTML, CSS, npm | Web interface and monitoring dashboard |
| Backend | FastAPI | SQLAlchemy |

## System Architecture

The proposed system follows a modular architecture:

```text
              INDUCTION MOTOR
                      |
                      v
              SENSOR ACQUISITION
                      |
                      v
              EMBEDDED FIRMWARE
              Arduino IDE / PlatformIO
                      |
                      v
              BACKEND / API
                      |
                      v
              MySQL DATABASE
                      |
          +-----------+-----------+
          |                       |
          v                       v
   DATA PROCESSING         HISTORICAL DATA
   Cleaning / EDA             ANALYSIS
          |                       |
          v                       v
   FEATURE EXTRACTION       LINEAR REGRESSION
          |                       |
          v                       v
   KNN CLASSIFICATION       TREND ESTIMATION
          |                       |
          +-----------+-----------+
                      |
                      v
                 WEB DASHBOARD
                   Plain HTML/CSS/JS
```


## Core Modules

### 1. Database Initialization — MySQL

**Status: Completed**

The database module manages structured historical measurements, timestamps, and processed monitoring results.

Planned functionality includes:

- Database and table initialization.
- Sensor measurement storage.
- Timestamp-based historical data retrieval.
- Data integrity and validation.
- Database integration with the backend and machine learning pipeline.

### 2. Data Cleaning and Exploratory Data Analysis

**Status: Data Cleaning Completed | EDA Testing**

The data processing module prepares acquired measurements for subsequent statistical analysis and machine learning.

Data cleaning activities include:

- Handling missing or invalid measurements.
- Removing duplicated records.
- Checking data types and numerical consistency.
- Preparing cleaned datasets for further analysis.

Planned EDA activities include:

- Statistical descriptions of motor operating data.
- Sensor measurement distributions.
- Correlation analysis.
- Outlier investigation.
- Time-series visualization.
- Feature distribution analysis across motor conditions.

### 3. Motor Fault Classification — KNN

**Status: Testing**

K-Nearest Neighbors is intended to classify motor operating conditions using features derived from sensor measurements.

The classification pipeline will include:

1. Feature selection and extraction.
2. Feature normalization or standardization.
3. Training and testing dataset preparation.
4. KNN model training.
5. Hyperparameter tuning, including the number of neighbors (`k`).
6. Classification performance evaluation.

Evaluation metrics will include accuracy, precision, recall, F1-score, and confusion matrix analysis.

Fault categories will be finalized based on the available labeled dataset and experimental validation.

### 4. Breakdown Prediction — Linear Regression

**Status: Planned**

Linear Regression will be investigated to model changes in motor condition indicators over time.

The proposed implementation includes:

- Historical condition indicator analysis.
- Degradation trend estimation.
- Regression model fitting.
- Future condition indicator estimation.
- Maintenance threshold-crossing estimation.

Model performance will be evaluated using MAE, RMSE, and coefficient of determination (R²), where applicable.

**Note:** Linear Regression alone does not establish a reliable motor breakdown prediction model. Threshold-crossing estimates will be treated as preliminary projections and will require experimental validation before being interpreted as failure or remaining-useful-life predictions.

### 5. Embedded Firmware

**Status: In Progress**

Firmware development will use C/C++ with Arduino-compatible microcontrollers.

Supported development environments:

- Arduino IDE
- PlatformIO

Planned firmware responsibilities include sensor interfacing, signal acquisition, measurement validation, basic signal conditioning, and communication with the data acquisition backend.

Firmware source files may include:

- `.ino` — Arduino sketches.
- `.cpp` — C++ implementation files.
- `.h` — Header files and interface definitions.

Hardware configuration and communication protocols will be documented as development progresses.

### 6. Web-Based Monitoring Interface

**Status: In Progress**

A JavaScript-based frontend will be developed using an npm-managed development environment.

Planned dashboard functionality includes:

- Motor monitoring visualization.
- Historical sensor measurements.
- Motor fault classification results.
- Degradation trend visualization.
- Maintenance prediction indicators.
- Communication with the backend API.

The specific frontend framework and build configuration are not yet finalized.

## Proposed Repository Structure

The following structure is a development target rather than a representation of the current repository contents.

```text
Motor-Faults-Classification-Using-KNN/
|
|-- database/
|   |-- init.sql
|   |-- schema.sql
|
|-- data/
|   |-- raw/
|   |-- cleaned/
|   |-- processed/
|
|-- notebooks/
|   |-- data_cleaning.ipynb
|   |-- eda.ipynb
|
|-- ml/
|   |-- knn_classifier.py
|   |-- linear_regression.py
|   |-- preprocessing.py
|   |-- evaluation.py
|
|-- firmware/
|   |-- arduino/
|   |   |-- main.ino
|   |
|   |-- platformio/
|       |-- platformio.ini
|       |-- src/
|       |   |-- main.cpp
|       |-- include/
|           |-- config.h
|
|-- backend/
|   |-- README.md
|
|-- frontend/
|   |-- package.json
|   |-- src/
|   |-- public/
|
|-- docs/
|   |-- architecture/
|   |-- experiments/
|
|-- requirements.txt
|-- .gitignore
|-- LICENSE
|-- README.md
```

## Installation and Development Setup

1. Install Python 3.12.
2. Run `.\run.ps1`.

`run.ps1` automatically creates `.venv`, installs the project from `pyproject.toml`,
creates `.env` from `.env.example` on first run, initializes the database, and starts
the application. The separate `setup.ps1` script is no longer required.

For a manual editable installation:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install --editable ".[test]"
montreal-vt
```

### MySQL Database

Database initialization scripts will be provided in the `database/` directory.

Once available, the database can be initialized using the project's SQL scripts and appropriate MySQL credentials.

### Frontend

1. Run run.ps1
2. Ctrl+Click on localhost link.

### Firmware & ESP32-S3 Live Serial Acquisition

1. Flash `firmware/isps/main/montreal_vt_esp32s3.ino` to your ESP32-S3 using Arduino IDE (see `firmware/isps/README.md` for pin mapping, required Arduino libraries, and the NDJSON serial protocol).
2. Close Arduino Serial Monitor so the serial port is free.
3. Start the dashboard (`.\run.ps1`) on the same PC connected to the ESP32, switch **Source** to **Live Acquisition (ESP32-S3)**, select the serial port and baud rate (`115200` default), and click **Connect & Start**. The port list refreshes automatically while live mode is selected; use the refresh button to scan immediately.
4. Optional defaults (`SERIAL_PORT`, `SERIAL_BAUD_RATE`, `SERIAL_SAMPLING_RATE`) can also be configured in `.env` (see `.env.example`).

If the port list is empty, confirm Windows Device Manager shows a COM port for the ESP32 and that the USB cable supports data. Install the USB-to-serial driver required by the board if no COM port appears. The dashboard can only list ports visible to the PC running its Python server.

## Development Roadmap

| No. | Development Task | Status |
|---|---|---|
| 1 | Data Cleaning | Completed |
| 2 | MySQL Database Initialization | Completed |
| 3 | Exploratory Data Analysis (EDA) | Completed |
| 4 | Feature Engineering and Extraction | Compleyed |
| 5 | KNN Fault Classification | Completed |
| 6 | Linear Regression for Degradation Prediction | Pending |
| 7 | Embedded Firmware Development | Pending |
| 8 | Frontend Development using npm | Testing |
| 9 | Backend and Database Integration | Compelted |
| 10 | System Integration and Validation | Pending |

## Development Status

**Current Phase: Signal Processing Handling Tasting**

The project is not yet a fully operational motor fault classification system.

Completed work:

- Initial dataset cleaning and preparation.
- Database initialization.
- Exploratory Data Analysis (EDA).
- KNN classifier
- Vibration severity trend bugfixes.

Ongoing work:

- Advanced fault frequency signature bugfixes.
- Temperature trend bugfixes.
- Winding current trend bugfixes.

Upcoming priorities:

- Login authorization
- Regression-based condition trend analysis.
- Embedded firmware and monitoring interface implementation.

## Engineering Considerations

The project will consider several factors affecting monitoring accuracy and predictive performance:

- Sensor measurement quality and calibration.
- Sampling frequency and signal integrity.
- Noise reduction and signal conditioning.
- Dataset labeling and class imbalance.
- Data leakage prevention during model validation.
- Appropriate feature scaling for distance-based KNN classification.
- Generalization across motor operating conditions.
- Reliability of degradation trends and maintenance estimates.

## Project Objectives

The principal objectives are to:

1. Establish a structured acquisition and database pipeline for motor monitoring.
2. Prepare and analyze operational measurements.
3. Develop a supervised KNN-based motor fault classifier.
4. Investigate linear regression for condition degradation forecasting.
5. Integrate embedded data acquisition with a web-based monitoring application.
6. Evaluate the system using reproducible experimental and statistical methods.

## Disclaimer

This repository is intended for engineering research and software development.

The fault classification and predictive maintenance components are under development and should not be considered validated industrial diagnostic or protection systems.

## License

A software license has not yet been specified.

---

**Project Status:** Active Development

**Research Areas:** Electrical Machines · Condition Monitoring · Signal Processing · Supervised Machine Learning · Embedded Systems · Industrial IoT