How to Run the System

Open the project folder named PythonxArduino in Visual Studio Code.

Run the Python script inside VS Code to start the communication process.

How the System Works

Python is used to read data from the Arduino Uno and send commands back to it.

The Python script also communicates with the database, saving data received from the Arduino and updating values when needed.

The workflow is:

Arduino → Python → Database → Website

Flow Explanation

The Arduino sends sensor data or status updates to Python.

Python saves the data into the database.

The website reads the updated data from the database and displays it to the user.

If the website or database changes (e.g., turning ON a light or moving a servo),
Python reads the database, updates the values, and then sends commands back to the Arduino to control the LED or servo motor.