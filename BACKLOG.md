# Issues and Backlog File

## Unfixed Bugs
### [BUG-001]: Current trend sampling rate probably not sufficient
* Status : Open
* Priority : High
* Found : 14/12/2026
* Affected files : [link](./config/threshold_config.py), [link](./web/templates/dashboard.html), [link](./web/static/js/dashboard.js)
* Description : Current trending sampling rate probably not sufficient beacuse it samples weirdly, it should be able to sample current trending and updated to the dashboard per 1s continously.
* STEPS TO REPRODUCE:
    1. Run the dashboard by running run.ps1
    2. Use SQLite Fallback to run simulation data.
    3. Current trend data seems plotting current data recursively.

### [BUG-002]: Rule-based analysis is not receiving any data from FFT
* Status : Open
* Priority : High
* Found : 14/12/2026
* Affected files : [link](./src/signal_processing/fault_frequency.py), [link](./src/signal_processing/fft_analysis.py)
* Description : Rule-based card doesn't receive any FFT data from FFT system.
* STEPS TO REPRODUCE:
    1. Run the dashboard using run.ps1
    2. Analyze the Shaft Harmonics and Spectral Signature Card.

## Feature Planned
### [FEAT-001]: Machine Breakdown Prediction Using Linear Regression
* Status : Open
* Priority : High
* Added : 14/12/2026
* Description : Dashboard should be able to predict failure on the machine by using parameter called 'Machine Health Index' and 'Remaining Useful Life' by using the obtained variable such as vibration decline, casing temperature, and
winding current compared to the Health machine category. Use linear regression to predict the breakdown.
* Steps:
    * [] Create parameter Machine Health Index (MHI) by calculating vibration severity, temperature trending, and winding current.
    * [] Fixed the healthy category as MHI = 100%, actual measurements compared to healthy.
    * [] Create parameter Remaining Useful Life (RUL) by comparing actual machine MHI to breakdown MHI (e.g : 50%).
    * Create the card on the dashboard.html and styles.css.

### [FEAT-002]: Change Database Management System
* Status : Open
* Priority : Low
* Added : 14/12/2026
* Description : PostgreSQL + TimescaleDB are more approriate DBMS for sensor data acqusition instead of MYSQL. Change the DBMS to Postgre is a low priority as the lecturer wouldn't even give this matter any attention.

### [FEAT-003]: Sensor Reading Date Range Selection for CSV Printing.
* Status : Open
* Priority : High
* Added : 14/12/2026
* Description : The system should be able to print .csv based on the range of date the user selected.
e.g : User selected date range from 12/12/2026 - 14/12/2026, so the user provided with options to print it to into .csv.

### [FEAT-004]: Smart .pdf printing
* Status : Open
* Priority : High
* Added : 14/12/2026
* Description :