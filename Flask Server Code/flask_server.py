# Ryan Cassy

from flask import Flask, Response, jsonify, request
import cv2
import torch
import mysql.connector
from collections import defaultdict
import serial
import time
import schedule
import threading
import base64
import datetime
import re

app = Flask(__name__)

# Load YOLOv5 model
model = torch.hub.load('ultralytics/yolov5', 'custom',
                       path='C:/Users/ASUS/Desktop/pythonProject/yolov5/runs/train/exp4/weights/best.pt')

detected_objects = []
object_counts = defaultdict(int)
feeding_times = []  # List to store feeding times
class_names = ['angelfish', 'goldfish']
goldfish_amount = 0.01  # Amount of food per goldfish (in grams)
angelfish_amount = 0.01  # Amount of food per angelfish (in grams)
ammonia_threshold = 1.5


class VideoCamera(object):
    def __init__(self):
        self.video = cv2.VideoCapture(0)

    def __del__(self):
        self.video.release()

    def draw_boxes(self, image, detected, class_names):
        global object_counts

        object_counts = defaultdict(int)

        # Iterate over detected object
        for obj in detected:
            xmin, ymin, xmax, ymax = map(int, obj[:4])
            # Get the label of the detected object
            label = int(obj[5])
            confidence = float(obj[4])  # Get the confidence score of the detection

            # Check if the confidence score is above a threshold
            if confidence > 0.3:
                if 0 <= label < len(class_names):
                    class_name = class_names[label]
                else:
                    class_name = 'unknown'

                if not any(obj['class_name'] == class_name for obj in detected_objects):
                    detected_objects.append({'class_name': class_name})

                # Increment the count for the detected class
                object_counts[class_name] += 1

                color = (173, 216, 230)
                if class_name == 'angelfish':
                    color = (255, 165, 0)
                elif class_name == 'goldfish':
                    color = (255, 0, 0)

                cv2.rectangle(image, (xmin, ymin), (xmax, ymax), color, 2)  # Draw bounding box
                label_text = f'{confidence:.2f}'  # Format confidence score as text
                text_color = (0, 255, 0)  # Text color
                cv2.putText(image, label_text, (xmin, ymin - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, text_color,
                            2)  # Add confidence score to image

        count_text = ', '.join(
            [f'{key}: {value}' for key, value in object_counts.items()])  # Create text for object counts
        cv2.putText(image, count_text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)  # Add object counts
        # to image

        return image

    # Get a frame from the camera with bounding boxes drawn.
    def get_frame(self, class_names):
        success, image = self.video.read()

        if success and image is not None:
            results = model(image)
            detected = results.xyxy[0].cpu().numpy()

            image_with_boxes = self.draw_boxes(image.copy(), detected, class_names)

            _, buffer = cv2.imencode('.jpg', image_with_boxes)  # Encode the frame to JPEG format
            image_base64 = base64.b64encode(buffer).decode('utf-8')  # Convert the encoded frame to base64 string

            return image_base64

    # Capture an image from the camera and count detected objects.
    def capture_image(self):
        success, image = self.video.read()

        if success and image is not None:
            results = model(image)  # Perform object detection on the frame
            detected = results.xyxy[0].cpu().numpy()  # Get the detected objects

            self.draw_boxes(image.copy(), detected, class_names)  # Draw bounding boxes on the frame

            return dict(object_counts)  # Return the counts of detected objects

        return None


video_camera = VideoCamera()


# Generator function for streaming video frames
def generate():
    while True:
        image_base64 = video_camera.get_frame(class_names)
        if image_base64 is not None:
            image_bytes = base64.b64decode(image_base64)

            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + image_bytes + b'\r\n\r\n')


# Endpoint for streaming video feed
@app.route('/video_feed')
def video_feed():
    return Response(generate(), mimetype='multipart/x-mixed-replace; boundary=frame')


# Method to store sensor parameters in the database
def store_parameters():
    try:
        ser = serial.Serial('COM6', 9600)
        time.sleep(5)
        parameters = []
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )
        try:
            for _ in range(5):
                data = ser.readline().decode().strip()
                values = data.split(":")
                parameters = [float(values[0]), float(values[1]), float(values[2])]
        finally:
            ser.close()

        timestamp = int(time.time())
        cursor = mydb.cursor()
        sql_insert = "INSERT INTO parameter_log (timestamp,pH,ammonia,temp) VALUES  (%s, %s, %s, %s)"
        val = (timestamp, parameters[0], parameters[1], parameters[2])
        cursor.execute(sql_insert, val)
        mydb.commit()
    except Exception as e:
        print("An error occurred:", e)
    finally:
        if 'mydb' in locals():
            mydb.close()


# Scheduling sensor parameter storage
schedule.every().hour.do(store_parameters)


# Thread function to run scheduled tasks
def schedule_job_1():
    while True:
        schedule.run_pending()
        time.sleep(1)


scheduler_thread_1 = threading.Thread(target=schedule_job_1)
scheduler_thread_1.daemon = True
scheduler_thread_1.start()


# Endpoint to retrieve detected objects
@app.route('/object_detected')
def object_detected():
    mydb = mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="aquarium"
    )
    cursor = mydb.cursor()
    results = []

    for x in detected_objects:
        species = x.get('class_name', None)

        if species is not None:
            cursor.execute("SELECT * FROM fish WHERE species = %s;", (species,))
            result = cursor.fetchall()

            results.extend(result)

    return jsonify(results)


# Endpoint to send sensor parameters
@app.route('/parameters')
def send_para():
    ser = serial.Serial('COM6', 9600)
    time.sleep(5)
    parameters = []
    try:
        for x in range(5):
            data = ser.readline().decode().strip()
            values = data.split(":")
            status = ""
            if float(values[3]) >= 5.5:
                status = "Low"
            elif float(values[3]) <= 3.5:
                status = "Full"
            else:
                status = "Optimal"

            parameters = [
                {'ph': float(values[0]), 'ammonia': float(values[1]), 'temp': float(values[2]), 'status': status}]
    finally:
        ser.close()
    # parameters = [{'ph': 11, 'ammonia': 0.6, 'temp': 25, 'status': "Low"}]
    return jsonify(parameters)


# Endpoint to capture image and count objects
@app.route('/capture')
def capture_and_count():
    object_counts = video_camera.capture_image()
    if object_counts is not None:
        return jsonify({'object_counts': dict(object_counts)})
    else:
        return jsonify({'error': 'Failed to capture image.'})


# Endpoint to retrieve aquarium list
@app.route('/aquarium_list')
def send_list():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )
        cursor = mydb.cursor(dictionary=True)

        cursor.execute("SELECT * FROM user_aquarium")
        results = cursor.fetchall()

        return jsonify(results)
    except Exception as e:
        print("Exception:", e)
        return jsonify({'error': 'Failed to retrieve aquarium list.'}), 500


# Endpoint to retrieve parameter log
@app.route('/parameter_log')
def send_data():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )

        cursor = mydb.cursor()
        results = []

        cursor.execute("SELECT * FROM parameter_log")
        result = cursor.fetchall()

        results.extend(result)

        return jsonify(results)
    except Exception as e:
        print("Exception:", e)
        return jsonify({'error': 'Failed to retrieve parameter log.'}), 500


# Endpoint to send live data
@app.route('/live_data')
def send_live_data():
    try:
        object_counts = video_camera.capture_image()
        if object_counts is not None:
            goldfish_count = object_counts.get('goldfish', 0)
            angelfish_count = object_counts.get('angelfish', 0)

            count = goldfish_count + angelfish_count
        else:
            count = 0

        data = {"count": count, "feed_times": feeding_times}
        print(data)

        return jsonify(data)
    except Exception as e:
        print("Exception:", e)
        return jsonify({'error': 'Failed to send data.'}), 500


# Endpoint to receive feeding schedule
@app.route('/set_feeding_times', methods=['POST'])
def receive_schedule():
    try:
        data = request.get_json()
        feed_times = data.get('data')
        if feed_times:
            for time in feed_times:
                feeding_times.append(time)
                print(time)
            return jsonify({'message': 'Feeding times added successfully'}), 200
        else:
            return jsonify({'error': 'No feeding times provided.'}), 400
    except Exception as e:
        return jsonify({'error': f'Error: {e}'}), 500


# Method to check feeding times and initiate feeding
def check_feeding_times():
    current_time = datetime.datetime.now().time()
    # If there are feeding times scheduled
    if feeding_times:
        for feeding_time in feeding_times:
            # Match time pattern in feeding time string
            time_str_match = re.search(r'\b(\d+:\d+)\b', feeding_time)
            if time_str_match:
                time_str = time_str_match.group(1)
                hour, minute = map(int, time_str.split(':'))
                # If current time matches feeding time
                if current_time.hour == hour and current_time.minute == minute:
                    feeding_times.remove(feeding_time)
                    parameter_data = read_sensor_data()
                    # Get ammonia level from sensor data
                    ammonia_level = float(parameter_data[1])
                    # If ammonia level is high exit loop
                    if ammonia_level >= ammonia_threshold:
                        insert_report("Schedule Feed", 0, "pass")
                        break
                    else:
                        while True:
                            # Capture image and count objects
                            object_counts = video_camera.capture_image()
                            if object_counts:
                                print(object_counts)
                                goldfish_count = object_counts.get('goldfish', 0)
                                angelfish_count = object_counts.get('angelfish', 0)
                                total_food = goldfish_amount * goldfish_count + angelfish_amount * angelfish_count
                                total_food = round(total_food, 2)
                                print(total_food)
                                ser = serial.Serial('COM6', 9600)
                                time.sleep(5)
                                # Send feed command via serial connection
                                feed_cmd = f'#feed:{total_food}\r\n'
                                ser.write(feed_cmd.encode())
                                ser.close()
                                time.sleep(15)
                                # Insert feeding report with status 'pass'
                                insert_report("Schedule Feed", total_food, "pass")
                                break
                            else:
                                print("Not detected, trying again...")
                                time.sleep(1)


schedule.every().minute.do(check_feeding_times)


# Scheduling feeding time check
def schedule_job_2():
    while True:
        schedule.run_pending()
        time.sleep(1)


scheduler_thread_2 = threading.Thread(target=schedule_job_2)
scheduler_thread_2.daemon = True
scheduler_thread_2.start()


# Method to read sensor data
def read_sensor_data():
    data = None
    with serial.Serial('COM6', 9600, timeout=1) as ser:
        time.sleep(5)
        for _ in range(5):
            line = ser.readline().decode().strip()
            if line:
                data = line.split(":")
    return data


# Endpoint to receive aquarium data
@app.route('/aqua_data', methods=['POST'])
def receive_data():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )
        name = request.form.get('name')
        type = request.form.get('dropdownValue')
        date = request.form.get('date')
        length = request.form.get('length')
        width = request.form.get('width')
        height = request.form.get('height')
        volume = request.form.get('volume')

        cursor = mydb.cursor()
        sql_insert = "INSERT INTO user_aquarium (aqua_name,type,date,length,width,height,volume) VALUES  (%s, %s, %s, %s,%s, %s, %s)"
        val = (name, type, date, length, width, height, volume)
        cursor.execute(sql_insert, val)
        mydb.commit()

        return jsonify({'message': 'Data received and inserted successfully.'}), 200
    except Exception as e:
        print("Exception while processing received data:", e)
        return jsonify({'error': 'Failed to process received data.'}), 500


# Endpoint to edit aquarium data
@app.route('/edit', methods=['POST'])
def manage_db():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )

        aqua_id = int(request.form.get('id'))
        name = request.form.get('name')
        waterType = request.form.get('type')
        date = request.form.get('date')
        length = request.form.get('length')
        width = request.form.get('width')
        height = request.form.get('height')
        volume = request.form.get('volume')
        print(waterType)

        cursor = mydb.cursor()
        sql_update = "UPDATE user_aquarium SET aqua_name = %s, type = %s,date = %s,length = %s,width = %s,height = %s, " \
                     "volume = %s WHERE aqua_id = %s "
        valupdate = (name, waterType, date, length, width, height, volume, aqua_id)
        cursor.execute(sql_update, valupdate)
        mydb.commit()

        return jsonify({'message': 'Data updated successfully.'}), 200
    except Exception as e:
        print("Exception while processing received data:", e)
        return jsonify({'error': 'Failed to update data.'}), 500


# Endpoint to delete aquarium data
@app.route('/delete', methods=['POST'])
def delete_data():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )

        aqua_id = int(request.form.get('id'))

        cursor = mydb.cursor()
        sql_remove = "DELETE FROM user_aquarium WHERE aqua_id = %s"
        cursor.execute(sql_remove, (aqua_id,))
        mydb.commit()

        return jsonify({'message': 'Data deleted successfully.'}), 200
    except Exception as e:
        print("Exception while processing received data:", e)
        return jsonify({'error': 'Failed to delete data.'}), 500


# Endpoint to handle instant feeding request
@app.route('/instant_feed', methods=['POST'])
def feed_request():
    try:
        message = request.form.get('request')
        if message == 'feed':
            parameterData = read_sensor_data()
            if float(parameterData[1]) >= ammonia_threshold:
                insert_report("Instant Feed", 0, "fail")
                return jsonify({'message': 'ammonia-high'}), 200
            else:
                while True:
                    object_counts = video_camera.capture_image()
                    if object_counts:
                        goldfish_count = object_counts.get('goldfish', 0)
                        angelfish_count = object_counts.get('angelfish', 0)
                        total_food = goldfish_amount * goldfish_count + angelfish_amount * angelfish_count
                        total_food = round(total_food, 2)
                        ser = serial.Serial('COM6', 9600)
                        time.sleep(5)
                        feed_cmd = f'#feed:{total_food}\r\n'
                        ser.write(feed_cmd.encode())
                        ser.close()
                        time.sleep(15)
                        insert_report("Instant Feed", total_food, "pass")
                        break
                    else:
                        print("Not detected, trying again...")
                        time.sleep(1)
            return jsonify({'message': 'Request Accepted.'}), 200

    except Exception as e:
        print(f"Exception while processing received data: {e}")
        return jsonify({'error': 'Failed to process received data.'}), 500


# Method to insert feeding report into database
def insert_report(feedOption, totalFood, message):
    status = ""
    parameters = {}
    current_time = datetime.datetime.now()
    fed_time = current_time.strftime('%H:%M')
    current_date = datetime.date.today()

    mydb = mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="aquarium"
    )

    ser = serial.Serial('COM6', 9600)
    time.sleep(10)
    try:
        for x in range(5):
            data = ser.readline().decode().strip()
            values = data.split(":")
            if len(values) == 4:
                try:
                    parameters = {'ph': float(values[0]), 'ammonia': float(values[1]), 'temp': float(values[2])}
                except ValueError:
                    print("Error converting data to floats.")
                break
            else:
                print("Incomplete data received.")
    except Exception as e:
        print(f"Exception while reading from serial: {e}")
    finally:
        ser.close()

        if parameters and message == 'pass':
            status = f'Feeding successfully completed at {fed_time}, total feed amount dispensed was {totalFood} grams.'
        elif parameters:
            status = f'Feeding at {fed_time} was unsuccessful due to high ammonia levels in the water.'
        else:
            status = "Failed to receive valid sensor data."

        cursor = mydb.cursor()
        sql_insert = """
            INSERT INTO feeding_log (option, date, fed_time, calculatedFood, pH, ammonia, temp, report)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        if parameters:
            cursor.execute(sql_insert, (
            feedOption, current_date, fed_time, totalFood, parameters['ph'], parameters['ammonia'], parameters['temp'],
            status))
            mydb.commit()
        cursor.close()
        mydb.close()


# Endpoint to send feeding log
@app.route('/feed_log')
def send_log():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )
        cursor = mydb.cursor(dictionary=True)

        cursor.execute("SELECT * FROM feeding_log")
        results = cursor.fetchall()

        return jsonify(results)
    except Exception as e:
        print("Exception:", e)
        return jsonify({'error': 'Failed to retrieve.'}), 500


# Endpoint to remove feeding time
@app.route('/remove_time', methods=['POST'])
def schedule_remover():
    try:
        message = request.form.get('request')
        if message in feeding_times:
            feeding_times.remove(message)
            return jsonify({'message': 'Feeding time removed.'}), 200
        else:
            return jsonify({'message': 'Feeding time not found.'}), 404
    except Exception as e:
        print("Exception while processing received data:", e)
        return jsonify({'error': 'Failed to process received data.'}), 500


# Endpoint to clear log data
@app.route('/clear_log', methods=['POST'])
def clean_log():
    try:
        mydb = mysql.connector.connect(
            host="localhost",
            user="root",
            password="",
            database="aquarium"
        )

        message = request.form.get('request')
        if message == 'log_clear_stat':
            cursor = mydb.cursor()
            sql_clear_table = "DELETE FROM parameter_log"
            cursor.execute(sql_clear_table)
            mydb.commit()
            return jsonify({'message': 'Data deleted successfully.'}), 200
        elif message == 'log_clear_feed':
            cursor = mydb.cursor()
            sql_clear_table = "DELETE FROM feeding_log"
            cursor.execute(sql_clear_table)
            mydb.commit()
            return jsonify({'message': 'Data deleted successfully.'}), 200
    except Exception as e:
        print("Exception while processing received data:", e)
        return jsonify({'error': 'Failed to delete data.'}), 500


# Starting Flask application
if __name__ == '__main__':
    store_parameters()
    check_feeding_times()
    app.run(host='0.0.0.0', debug=True)
