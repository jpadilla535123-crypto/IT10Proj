import serial
import mysql.connector
import time
import os
import sys
import subprocess
from flask import Flask

# Configuration
SERIAL_PORT = "COM10"   # Arduino COM port
BAUD_RATE = 9600
RESTART_INTERVAL = 300  # Restart every 5 minutes (300 seconds)

DB_CONFIG = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "",
    "database": "spotfinder"
}

# Connect to Arduino
ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
time.sleep(2)  # Wait for Arduino to start

# Connect to database
db = mysql.connector.connect(**DB_CONFIG)
cursor = db.cursor()

# Track system status
current_slot_status = {}
current_pole_position = None  # Current barrier position
stats = {
    "total_updates": 0,
    "skipped_updates": 0,
    "actual_db_updates": 0
}

def initialize_slot_statuses():
    """Load slot statuses from database"""
    global current_slot_status
    try:
        cursor.execute("SELECT id, status FROM parking_spaces")
        for id, status in cursor.fetchall():
            current_slot_status[id] = status
        print(f"Initialized {len(current_slot_status)} slot statuses")
    except Exception as e:
        print(f"Error initializing slot statuses: {e}")

def update_slot_status(id, new_status, from_arduino=True):
    """Update slot status in database if changed"""
    global stats
    stats["total_updates"] += 1
    
    try:
        current_status = current_slot_status.get(id)
        
        # Python can't update database to reserved status
        if not from_arduino and new_status == "reserved":
            print(f"Python blocked: Cannot set slot {id} to 'reserved' status")
            return False
        
        # Arduino can't send reserved status to Python
        if from_arduino and new_status == "reserved":
            print(f"Arduino blocked: Cannot send 'reserved' status to Python")
            return False
        
        # Don't change reserved slots unless to maintenance
        if from_arduino and current_status == "reserved" and new_status not in ["reserved", "maintenance"]:
            return False
        
        # Only update if status actually changed
        if current_status != new_status:
            # Update database
            try:
                cursor.execute("""
                    UPDATE parking_spaces
                    SET status = %s
                    WHERE id = %s
                """, (new_status, id))

                db.commit()
                
                # Update tracking
                current_slot_status[id] = new_status
                stats["actual_db_updates"] += 1
                
            except Exception as db_error:
                print(f"Database update failed for slot {id}: {db_error}")
                db.rollback()
                return False
            
            return True
        else:
            # Status unchanged, but process maintenance messages
            if from_arduino and new_status == "maintenance":
                return True
            else:
                stats["skipped_updates"] += 1
                return False
    except Exception as e:
        print(f"Error updating slot {id}: {e}")
        return False

def notify_arduino_status(slot_num, status):
    """Send status to Arduino"""
    try:
        message = f"{slot_num}:{status}\n"
        ser.write(message.encode())
        ser.flush()
    except Exception as e:
        print(f"Error notifying Arduino for slot {slot_num}: {e}")

def send_reserved_to_arduino(slot_num):
    """Send reserved status to Arduino"""
    try:
        message = f"{slot_num}:reserved\n"
        ser.write(message.encode())
        ser.flush()
        print(f"Sent reserved status to Arduino for slot {slot_num}")
    except Exception as e:
        print(f"Error sending reserved status to Arduino for slot {slot_num}: {e}")

def clear_reserved_from_arduino(slot_num):
    """Clear reserved status from Arduino"""
    try:
        message = f"{slot_num}:vacant\n"
        ser.write(message.encode())
        ser.flush()
        print(f"Cleared reserved status from Arduino for slot {slot_num} (sent vacant)")
    except Exception as e:
        print(f"Error clearing reserved status from Arduino for slot {slot_num}: {e}")

def send_pole_position_command(position):
    """Send barrier position to Arduino"""
    try:
        message = f"pole:{position}\n"
        ser.write(message.encode())
        ser.flush()
        print(f"Sent pole position command: {position}")
    except Exception as e:
        print(f"Error sending pole position command: {e}")

def handle_sensor_failure(slot_num):
    """Handle sensor failure"""
    try:
        result = update_slot_status(slot_num, "maintenance", from_arduino=True)
        return result
    except Exception as e:
        print(f"Error handling sensor failure for slot {slot_num}: {e}")
        return False

def check_pole_position():
    """Check database for barrier position changes"""
    global current_pole_position
    try:
        cursor.execute("SHOW TABLES LIKE 'pole_position'")
        if cursor.fetchone():
            cursor.execute("SELECT position FROM pole_position LIMIT 1")
            result = cursor.fetchone()
            if result:
                position = result[0]
                if current_pole_position != position:
                    current_pole_position = position
                    send_pole_position_command(position)
        else:
            cursor.execute("SHOW COLUMNS FROM parking_spaces LIKE 'pole_position'")
            if cursor.fetchone():
                cursor.execute("SELECT pole_position FROM parking_spaces WHERE id = 5")
                result = cursor.fetchone()
                if result and result[0]:
                    position = result[0]
                    if current_pole_position != position:
                        current_pole_position = position
                        send_pole_position_command(position)
    except Exception as e:
        print(f"Error checking pole position: {e}")

def check_and_sync_reserved_slots():
    """Check and sync reserved slots"""
    try:
        db.commit()
        cursor.execute("SELECT id, status FROM parking_spaces")
        all_slots = cursor.fetchall()
        
        for id, db_status in all_slots:
            current_status = current_slot_status.get(id)
            if current_status != db_status:
                if current_status == "reserved" and db_status != "reserved":
                    clear_reserved_from_arduino(id)
                    print(f"Database changed slot {id} from reserved to {db_status} - cleared reserved from Arduino")
                current_slot_status[id] = db_status
                if db_status == "reserved":
                    send_reserved_to_arduino(id)
                    print(f"Database changed slot {id} to reserved - sent to Arduino")
    except Exception as e:
        print(f"Error checking reserved slots: {e}")

def send_reserved_command(slot_num):
    """Manually send reserved status to Arduino"""
    send_reserved_to_arduino(slot_num)

def clear_reserved_command(slot_num):
    """Manually clear reserved status from Arduino"""
    clear_reserved_from_arduino(slot_num)

def test_database_reserved_sync():
    """Test database reserved sync"""
    try:
        print("Testing database reserved sync...")
        cursor.execute("SELECT id, status FROM parking_spaces WHERE status = 'reserved'")
        reserved_slots = cursor.fetchall()
        if reserved_slots:
            print(f"Found {len(reserved_slots)} reserved slots in database:")
            for id, status in reserved_slots:
                print(f"  Slot {id}: {status}")
                send_reserved_to_arduino(id)
        else:
            print("No reserved slots found in database")
    except Exception as e:
        print(f"Error testing database reserved sync: {e}")

def test_serial_communication():
    """Test Arduino connection"""
    try:
        test_message = "5:reserved\n"
        ser.write(test_message.encode())
        ser.flush()
        return True
    except Exception as e:
        print(f"Serial communication test failed: {e}")
        return False

def handle_slot2_forced_maintenance():
    """Handle slot 2 forced maintenance"""
    try:
        cursor.execute("SELECT id, status FROM parking_spaces WHERE id = %s", (2,))
        result = cursor.fetchone()
        if result:
            slot_id, current_status = result
            if current_status != "maintenance":
                cursor.execute("UPDATE parking_spaces SET status = 'maintenance' WHERE id = %s", (2,))
                db.commit()
                current_slot_status[2] = "maintenance"
        else:
            print("Slot 2 not found in database")
    except Exception as e:
        print(f"Error handling Slot 2 forced maintenance: {e}")

def restart_system():
    """Restart the parking system"""
    try:
        print(f"\n{'='*50}")
        print("SYSTEM RESTART INITIATED")
        print(f"Restarting after {RESTART_INTERVAL} seconds of operation")
        print(f"{'='*50}\n")
        if 'cursor' in globals():
            cursor.close()
        if 'db' in globals():
            db.close()
        if 'ser' in globals():
            ser.close()
        python_executable = sys.executable
        script_path = os.path.abspath(__file__)
        subprocess.Popen([python_executable, script_path])
        sys.exit(0)
    except Exception as e:
        print(f"Error during system restart: {e}")
        sys.exit(1)

# Initialize system
initialize_slot_statuses()
system_start_time = time.time()

print("SpotFinder Parking System Started")
print("Arduino ↔ Python ↔ Database Communication")
print("System Rules:")
print("- Python can send 'reserved' status to Arduino")
print("- Python can't update database to 'reserved' status")
print("- Python can read and sync 'reserved' from database")
print("- Arduino can't send 'reserved' status to Python")
print("- Use send_reserved_command(slot_num) to send reserved to Arduino")
print("- Use clear_reserved_command(slot_num) to clear reserved from Arduino")
print(f"- System will automatically restart every {RESTART_INTERVAL} seconds")

if test_serial_communication():
    print("Arduino connection test passed")
    test_database_reserved_sync()
else:
    print("Arduino connection test failed - check connection")

try:
    while True:
        current_time = time.time()
        elapsed_time = current_time - system_start_time
        if elapsed_time >= RESTART_INTERVAL:
            restart_system()
        
        line = ser.readline().decode("utf-8").strip()
        if line:
            print(f"Arduino: {line}")
            if ":" in line:
                try:
                    slot, status = line.split(":", 1)
                    slot = slot.strip()
                    status = status.strip()
                    if slot.startswith("slot") and slot[4:].isdigit():
                        slot_num = int(slot[4:])
                        # Handle only slots 1, 2, 3
                        if slot_num in [1, 2, 3]:
                            if status in ["vacant", "occupied", "reserved", "maintenance"]:
                                if slot_num == 2 and status == "maintenance":
                                    if current_slot_status.get(2) != "maintenance":
                                        current_slot_status[2] = "maintenance"
                                        cursor.execute(
                                            "UPDATE parking_spaces SET status = 'maintenance' WHERE id = 2"
                                        )
                                        db.commit()
                                result = update_slot_status(slot_num, status)
                except ValueError:
                    pass
                except Exception as e:
                    print(f"Error processing Arduino message: {e}")
            else:
                if line.strip():
                    if "Slot 2" in line and "Forced Maintenance" in line:
                        if current_slot_status.get(2) != "maintenance":
                            current_slot_status[2] = "maintenance"
                            cursor.execute(
                                "UPDATE parking_spaces SET status = 'maintenance' WHERE id = 2"
                            )
                            db.commit()

        if 'db_check_counter' not in globals():
            db_check_counter = 0
        db_check_counter += 1
        check_and_sync_reserved_slots()
        check_pole_position()

        time.sleep(0.1)

        if stats["total_updates"] > 0 and stats["total_updates"] % 200 == 0:
            total = stats["total_updates"]
            if total > 0:
                efficiency = (stats["skipped_updates"] / total) * 100
                print(f"Efficiency: {stats['skipped_updates']}/{total} updates skipped ({efficiency:.1f}%)")

        if int(elapsed_time) % 30 == 0 and elapsed_time > 0:
            remaining_time = RESTART_INTERVAL - elapsed_time
            if remaining_time > 0:
                print(f"System uptime: {int(elapsed_time)}s | Restart in: {int(remaining_time)}s")

except KeyboardInterrupt:
    print("Stopping bridge...")
finally:
    cursor.close()
    db.close()
    ser.close()
