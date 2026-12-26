#include <Wire.h>
#include <Servo.h>
#include <HX711_ADC.h>
#include <OneWire.h>
#include <DallasTemperature.h>

// Define constants used for the ammonia sensor calculation
#define RL 47
#define m -0.263
#define b 0.42
#define Ro 20
#define MQ_sensor A3

// Initialize servo objects for mechanical movement
Servo servo1, servo2;

// Define pin connections for the HX711 load cell amplifier
const int HX711_dout = 3;  // MCU > HX711 DOUT pin
const int HX711_sck = 2;   // MCU > HX711 SCK pin
HX711_ADC LoadCell(HX711_dout, HX711_sck);

// Define pin for DS18B20 temperature sensor
const int SENSOR_PIN = 11; 
OneWire oneWire(SENSOR_PIN);
DallasTemperature tempSensor(&oneWire);

float tempCelsius;  // Variable to store the temperature in Celsius

unsigned long previousMillis = 0;
const long interval = 500L;
float calibration_value = 21.34 - 0.7;  // Calibration offset for pH sensor
unsigned long int avgval;
int buffer_arr[10], temp;
float ph_act;
bool reached = false;
float amount;

// Define pins for the ultrasonic sensor
const int TRIG_PIN = 6;
const int ECHO_PIN = 7;

void setup() {
  Wire.begin();  // Start I2C communication
  Serial.begin(9600);  // Start serial communication at 9600 baud
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  servo1.attach(5);  // Attach servo on pin 5
  servo1.write(160); // Set initial servo position
  servo2.attach(4);  // Attach servo on pin 4
  servo2.write(0);   // Set initial servo position
  tempSensor.begin();  // Initialize the DS18B20 temperature sensor

  LoadCell.begin();
  float calibrationValue = 696.0;  // Calibration value for the load cell
  LoadCell.start(2000, true);
  LoadCell.setCalFactor(calibrationValue);
}

// Function to measure pH from analog sensor and calculate the pH value
float pH_Meter() {
  unsigned long currentMillis = millis();

  float ph_act_result = 0.0;

  if (currentMillis - previousMillis >= interval) {
    previousMillis = currentMillis;

    // Read sensor 10 times, sort the readings, and calculate the average of the middle 6 values
    for (int i = 0; i < 10; i++) {
      buffer_arr[i] = analogRead(A2);
      delay(30);
    }

    // Sort readings using bubble sort
    for (int i = 0; i < 9; i++) {
      for (int j = i + 1; j < 10; j++) {
        if (buffer_arr[i] > buffer_arr[j]) {
          temp = buffer_arr[i];
          buffer_arr[i] = buffer_arr[j];
          buffer_arr[j] = temp;
        }
      }
    }

    avgval = 0;
    for (int i = 2; i < 8; i++) {
      avgval += buffer_arr[i];
    }

    // Calculate the actual pH value using the average voltage and calibration value
    float volt = (float)avgval * 5.0 / 1024 / 6;
    ph_act_result = -5.70 * volt + calibration_value;
  }

  return ph_act_result;
}

// Function to measure ammonia concentration based on the MQ sensor readings
float ammonia_Meter() {
  float VRL;
  float Rs;
  float ratio;
  VRL = analogRead(MQ_sensor) * (5.0 / 1023.0);
  Rs = ((5.0 * RL) / VRL) - RL;
  ratio = Rs / Ro;

  float ppm = pow(10, ((log10(ratio) - b) / m));

  return ppm;
}

// Request and read temperature from the DS18B20 sensor
float temperature_val() {
  tempSensor.requestTemperatures();            
  tempCelsius = tempSensor.getTempCByIndex(0);  

  return tempCelsius;
}

// Function to measure distance using ultrasonic sensor
float ultrasonic_dist() {
  float duration, distance;
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  duration = pulseIn(ECHO_PIN, HIGH);
  distance = duration * 0.034 / 2;

  return distance;
}

// Main loop that cycles through sensor readings and controls the feeding mechanism
void loop() {
  float pH_value = pH_Meter();
  float ppm_ammonia = ammonia_Meter();
  float dist = ultrasonic_dist();
  float temp = temperature_val();
  
  // Print sensor values to serial for debugging
  Serial.print(pH_value);
  Serial.print(":");
  Serial.print(ppm_ammonia);
  Serial.print(":");
  Serial.print(temp);
  Serial.print(":");
  Serial.println(dist);
  delay(500);

  unsigned long previousMillis = 0;  
  const long openInterval = 800;    
  const long closeInterval = 800;   
  bool servoOpened = false;          

  // Check for commands from serial and execute feeding operation if commanded
  if (Serial.available() > 0) {
    String command = Serial.readStringUntil('\n');
    if (command.startsWith("#feed")) {
      int colonIndex = command.indexOf(':');
      if (colonIndex != -1) {
        String valueString = command.substring(colonIndex + 1);
        amount = valueString.toFloat();
      }
      reached = false;

      LoadCell.tare();  // Reset load cell value to zero

      while (!reached) {
        LoadCell.update();
        float loadCellValue = LoadCell.getData();
        Serial.print("Load cell value: ");
        Serial.println(loadCellValue);
        if (loadCellValue >= amount) {
          reached = true;
        } else {
          unsigned long currentMillis = millis();

          // Control the servo based on timing to open/close feeding mechanism
          if (!servoOpened && currentMillis - previousMillis >= closeInterval) {
            servo1.write(100);               
            previousMillis = currentMillis;  
            servoOpened = true;              
          } else if (servoOpened && currentMillis - previousMillis >= openInterval) {
            servo1.write(160);              
            previousMillis = currentMillis;  
            servoOpened = false;            
          }
        }
      }
      servo1.write(160);
      delay(1000);
      servo2.write(70);  
      delay(1000);         
      servo2.write(0);   
    }
  }
}
