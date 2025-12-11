// SpotFinder Automated Parking System
// 5 parking slots with ultrasonic sensors and LED indicators
// Slot 2 is always in maintenance mode
// Slot 5 has a servo-controlled barrier pole

#include <Servo.h>

const int dataPin  = 8;   // Data pin for shift registers
const int latchPin = 9;   // Latch pin
const int clockPin = 10;  // Clock pin

// Servo motor for barrier pole
const int servoPin = 11;
Servo poleServo;
const int poleDownAngle = 100;   // Barrier down (reserved)
const int poleUpAngle = 180;     // Barrier up (available)

// Ultrasonic sensor pins
const int trigPin = 2;   // Shared trigger pin
const int echoPins[] = {3, 4, 5, 6, 7}; // Echo pins for each sensor
const int slotCount = sizeof(echoPins) / sizeof(echoPins[0]);

// Each slot has 3 LEDs: Green, Orange, Red
const int ledsPerSlot = 3;
const int greenOffset = 0;
const int orangeOffset = 1;
const int redOffset   = 2;

byte ledStates[2] = {0, 0};  // LED states for shift registers

const int distanceThreshold = 15;  // Distance threshold for occupied status (cm)

// Slot status overrides from database
String slotOverride[5];  // "vacant", "occupied", "reserved", "maintenance"

// Barrier pole position from database
String polePosition = "up";  // "up" or "down"

bool flashState = false;

void setup() {
  pinMode(dataPin, OUTPUT);
  pinMode(latchPin, OUTPUT);
  pinMode(clockPin, OUTPUT);
  pinMode(trigPin, OUTPUT);

  for (int i = 0; i < slotCount; i++) {
    pinMode(echoPins[i], INPUT);
    slotOverride[i] = "";  // no override at start
  }

  // Initialize barrier pole
  poleServo.attach(servoPin);
  poleServo.write(poleUpAngle);  // Start with barrier up
  delay(1000);  // Wait for servo to reach position

  Serial.begin(9600);
  Serial.println("Parking System Started");
  Serial.println("Barrier pole initialized to UP position");
  Serial.println("Pole position controlled by database");
}

// Update LED display
void updateShiftRegisters() {
  digitalWrite(latchPin, LOW);
  shiftOut(dataPin, clockPin, MSBFIRST, ledStates[1]); // High byte
  shiftOut(dataPin, clockPin, MSBFIRST, ledStates[0]); // Low byte
  digitalWrite(latchPin, HIGH);
}

// Turn LED on or off
void setLED(int ledIndex, bool state) {
  int byteIndex = ledIndex / 8;
  int bitIndex = ledIndex % 8;
  if (state) {
    ledStates[byteIndex] |= (1 << bitIndex);
  } else {
    ledStates[byteIndex] &= ~(1 << bitIndex);
  }
}

// Get distance from ultrasonic sensor
long getDistance(int echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  long duration = pulseIn(echoPin, HIGH, 60000); // 60ms timeout
  long distance = duration * 0.034 / 2;

  if (duration == 0) return -1; // No echo detected
  delay(50); // Prevent sensor interference
  return distance;
}

// Control barrier pole position
void controlPolePosition() {
  static int currentAngle = poleUpAngle;  // Current servo position
  static String lastPosition = "";        // Last position command
  
  // Only move if position changed
  if (polePosition != lastPosition) {
    lastPosition = polePosition;
    
    if (polePosition == "down") {
      // Move barrier down
      smoothMoveServo(currentAngle, poleDownAngle);
      currentAngle = poleDownAngle;
      Serial.print("Barrier moved DOWN - Database command");
    } else if (polePosition == "up") {
      // Move barrier up
      smoothMoveServo(currentAngle, poleUpAngle);
      currentAngle = poleUpAngle;
      Serial.print("Barrier moved UP - Database command");
    }
  }
}

// Smooth servo movement
void smoothMoveServo(int fromAngle, int toAngle) {
  int steps = abs(toAngle - fromAngle);
  int stepDelay = 30;  // Delay for smooth movement
  
  if (fromAngle < toAngle) {
    // Move up
    for (int i = fromAngle; i <= toAngle; i++) {
      poleServo.write(i);
      delay(stepDelay);
    }
  } else {
    // Move down
    for (int i = fromAngle; i >= toAngle; i--) {
      poleServo.write(i);
      delay(stepDelay);
    }
  }
}

void loop() {
  ledStates[0] = 0;
  ledStates[1] = 0;

  flashState = !flashState;  // Toggle flash state

  for (int i = 0; i < slotCount; i++) {
    int baseIndex = i * ledsPerSlot;
    int greenLED  = baseIndex + greenOffset;
    int orangeLED = baseIndex + orangeOffset;
    int redLED    = baseIndex + redOffset;
    
    String statusStr;

    // Force slot 2 into maintenance mode
    if (i == 1) {
      setLED(greenLED, false);
      if (flashState) {
        setLED(redLED, true);
        setLED(orangeLED, false);
      } else {
        setLED(redLED, false);
        setLED(orangeLED, true);
      }
      statusStr = "maintenance";
      Serial.print("Slot ");
      Serial.print(i + 1);
      Serial.println(" -> Forced Maintenance");
      
      // Send status to database
      Serial.print("slot");
      Serial.print(i + 1);
      Serial.print(":");
      Serial.println(statusStr);
      continue; // Skip sensor check for slot 2
    }
    
    // Check for maintenance override
    if (slotOverride[i] == "maintenance") {
      setLED(greenLED, false);
      if (flashState) {
        setLED(redLED, true);
        setLED(orangeLED, false);
      } else {
        setLED(redLED, false);
        setLED(orangeLED, true);
      }
      statusStr = "maintenance";
      Serial.print("Slot ");
      Serial.print(i + 1);
      Serial.print(" -> Status: ");
      Serial.println(statusStr);
      continue;
    }
    
    // Reserved slots: Check if physically occupied
    if (slotOverride[i] == "reserved") {
      // Check sensor for physical occupancy
      long dist = getDistance(echoPins[i]);
      
      if (dist == -1) {
        // Sensor failure - set to maintenance
        setLED(greenLED, false);
        if (flashState) {
          setLED(redLED, true);
          setLED(orangeLED, false);
        } else {
          setLED(redLED, false);
          setLED(orangeLED, true);
        }
        statusStr = "maintenance";
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: No echo (sensor failure)");
        Serial.print(" | Status: ");
        Serial.println(statusStr);
        
        // Send status to database
        Serial.print("slot");
        Serial.print(i + 1);
        Serial.print(":");
        Serial.println(statusStr);
      } else if (dist < distanceThreshold) {
        // Reserved slot is occupied - show red LED
        setLED(greenLED, false);
        setLED(orangeLED, false);
        setLED(redLED, true);
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: ");
        Serial.print(dist);
        Serial.print(" cm | Reserved slot OCCUPIED (red LED)");
        Serial.println(" | Status: reserved (not sent to database)");
        
        // Don't send reserved status to database
      } else {
        // Reserved slot is vacant - show orange LED
        setLED(greenLED, false);
        setLED(orangeLED, true);
        setLED(redLED, false);
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: ");
        Serial.print(dist);
        Serial.print(" cm | Reserved slot VACANT (orange LED)");
        Serial.println(" | Status: reserved (not sent to database)");
        
        // Don't send reserved status to database
      }
    } else {
      // Normal slot processing
      long dist = getDistance(echoPins[i]);
      
      if (dist == -1) {
        setLED(greenLED, false);
        if (flashState) {
          setLED(redLED, true);
          setLED(orangeLED, false);
        } else {
          setLED(redLED, false);
          setLED(orangeLED, true);
        }
        statusStr = "maintenance";
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: No echo (sensor failure)");
        Serial.print(" | Status: ");
        Serial.println(statusStr);
        
        Serial.print("slot");
        Serial.print(i + 1);
        Serial.print(":");
        Serial.println(statusStr);
      } else if (dist < distanceThreshold) {
        setLED(greenLED, false);
        setLED(orangeLED, false);
        setLED(redLED, true);
        statusStr = "occupied";
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: ");
        Serial.print(dist);
        Serial.print(" cm | Status: ");
        Serial.println(statusStr);
        
        Serial.print("slot");
        Serial.print(i + 1);
        Serial.print(":");
        Serial.println(statusStr);
      } else {
        setLED(greenLED, true);
        setLED(orangeLED, false);
        setLED(redLED, false);
        statusStr = "vacant";
        Serial.print("Slot ");
        Serial.print(i + 1);
        Serial.print(" -> Distance: ");
        Serial.print(dist);
        Serial.print(" cm | Status: ");
        Serial.println(statusStr);
        
        Serial.print("slot");
        Serial.print(i + 1);
        Serial.print(":");
        Serial.println(statusStr);
      }
    }
  }

  updateShiftRegisters();

  // Control barrier pole
  controlPolePosition();

  unsigned long tStart = millis();
  while ((millis() - tStart) < 1000) {
      if (Serial.available()) {
        String input = Serial.readStringUntil('\n');
        input.trim();
        int colonIndex = input.indexOf(':');
        if (colonIndex > 0) {
          String command = input.substring(0, colonIndex);
          String value = input.substring(colonIndex + 1);
          value.trim();
          command.trim();

          // Handle barrier pole command
          if (command == "pole") {
            if (value == "up" || value == "down") {
              polePosition = value;
              Serial.print("Pole position set to: ");
              Serial.println(value);
            } else {
              Serial.print("Invalid pole position: ");
              Serial.println(value);
            }
          }
          // Handle slot status commands
          else if (command.toInt() >= 1 && command.toInt() <= slotCount) {
            int slot = command.toInt();
            String cmd = value;

            if (cmd == "vacant" || cmd == "occupied" || cmd == "reserved" || cmd == "maintenance") {
              // Ignore override for slot 2 (forced maintenance)
              if (slot == 2) {
                Serial.println("Slot 2 is forced maintenance (ignoring overrides).");
              } else {
                slotOverride[slot - 1] = cmd;
                Serial.print("Slot ");
                Serial.print(slot);
                Serial.print(" override set to: ");
                Serial.println(cmd);
              }
            } else {
              Serial.print("Invalid command: ");
              Serial.print(slot);
              Serial.print(":");
              Serial.println(cmd);
            }
          } else {
            Serial.print("Invalid command format: ");
            Serial.println(input);
          }
        }
      }
  }
}
