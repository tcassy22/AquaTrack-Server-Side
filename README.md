# AquaTrack Server

The server and hardware code for AquaTrack, a smart aquarium system that recognises and counts fish, monitors water quality and feeds the fish automatically.

It works with the [AquaTrack mobile app](https://github.com/tcassy22/AquaTrack-Mobile-App).

## Features

- Live video with detected fish highlighted and counted
- Goldfish and angelfish detection using a custom-trained YOLOv5 model
- pH, ammonia, temperature and food level readings, with water quality logged every hour
- Feeding on request or at scheduled times, with the amount based on the number of fish
- Feeding blocked when ammonia reaches 1.5 ppm
- Feeding history with the water conditions at the time

## How it works

```mermaid
flowchart LR
    App[Mobile app] <-->|HTTP, port 5000| Server[Flask server]
    Camera[USB camera] --> Server
    Server <--> Model[YOLOv5 model]
    Server <--> Database[(MySQL)]
    Server <-->|USB serial| Arduino
    Sensors --> Arduino
    Arduino --> Feeder[Feeder servos]
```

The Arduino sends sensor readings over USB as `pH:ammonia:temperature:distance`. To feed the fish, the server counts them with the camera and sends `#feed:<grams>`. The Arduino then releases food until the load cell measures that weight.

## Hardware

| Part | Arduino pin |
| --- | --- |
| pH sensor | A2 |
| MQ gas sensor, for ammonia | A3 |
| HX711 load cell amplifier | 3 (DOUT), 2 (SCK) |
| Food release servo | 5 |
| Food drop servo | 4 |
| Ultrasonic sensor, for food level | 6 (TRIG), 7 (ECHO) |
| DS18B20 temperature sensor | 11 |

You also need a USB camera connected to the computer running the server.

## Setting it up

### 1. Arduino

1. Open `Arduino Code/automatic_feeder/automatic_feeder.ino` in the Arduino IDE.
2. Install the `HX711_ADC`, `OneWire` and `DallasTemperature` libraries. Install `Servo` too if your IDE doesn't include it.
3. Adjust the calibration values for your own pH sensor, ammonia sensor and load cell.
4. Upload the sketch and note the board's port.

### 2. Database

The server connects to a database named `aquarium` on `localhost`, as `root` with an empty password. These are the default settings in [XAMPP](https://www.apachefriends.org/).

The original database isn't included. This setup is based on how the server and app use the data:

```sql
CREATE DATABASE aquarium;
USE aquarium;

CREATE TABLE user_aquarium (
    aqua_id   INT AUTO_INCREMENT PRIMARY KEY,
    aqua_name VARCHAR(100),
    type      VARCHAR(20),
    date      VARCHAR(20),
    length    DOUBLE,
    width     DOUBLE,
    height    DOUBLE,
    volume    DOUBLE
);

-- Keep the columns of this table in this order
CREATE TABLE parameter_log (
    timestamp INT,
    pH        DOUBLE,
    ammonia   DOUBLE,
    temp      DOUBLE
);

CREATE TABLE feeding_log (
    feedID         INT AUTO_INCREMENT PRIMARY KEY,
    `option`       VARCHAR(30),
    date           VARCHAR(20),
    fed_time       VARCHAR(10),
    calculatedFood DOUBLE,
    pH             DOUBLE,
    ammonia        DOUBLE,
    temp           DOUBLE,
    report         VARCHAR(255)
);

-- Keep the columns of this table in this order
CREATE TABLE fish (
    fish_id   INT AUTO_INCREMENT PRIMARY KEY,
    species   VARCHAR(50),
    image_url VARCHAR(500),
    container DOUBLE,
    temp      DOUBLE,
    pH        DOUBLE,
    length    DOUBLE,
    content   TEXT
);
```

Add a row to `fish` for `goldfish` and one for `angelfish`. `container` is the recommended tank size in litres, `length` is in centimetres and `content` is the description shown in the app.

`option` is a reserved word in MySQL. If saving feeding reports fails, put backticks around it in the `INSERT INTO feeding_log` query in `flask_server.py`.

### 3. Server

You need Python 3 and a YOLOv5 model trained on two classes, in this order: angelfish, goldfish. The trained model isn't included in this repository.

Install the packages:

```bash
pip install flask opencv-python torch torchvision mysql-connector-python pyserial schedule
pip install -r https://raw.githubusercontent.com/ultralytics/yolov5/master/requirements.txt
```

Then change these values in `Flask Server Code/flask_server.py`:

| Setting | Current value | Change it to |
| --- | --- | --- |
| Model `path` | A folder on the original computer | The location of your `best.pt` file |
| Serial port | `COM6`, in several places | Your Arduino's port |
| Camera | `cv2.VideoCapture(0)` | Another number if you have more than one camera |

Start the database, connect the Arduino and camera, and run:

```bash
python "Flask Server Code/flask_server.py"
```

The server runs on port 5000. In the mobile app, enter the IP address of this computer. Both devices need to be on the same network.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/video_feed` | Live video with detected fish |
| `GET` | `/capture` | Count the fish in the current image |
| `GET` | `/live_data` | Fish count and scheduled feeding times |
| `GET` | `/object_detected` | Information about the species seen so far |
| `GET` | `/parameters` | Current sensor readings and food level |
| `GET` | `/parameter_log` | Hourly sensor history |
| `GET` | `/feed_log` | Feeding history |
| `GET` | `/aquarium_list` | Saved aquariums |
| `POST` | `/aqua_data` | Add an aquarium |
| `POST` | `/edit` | Edit an aquarium |
| `POST` | `/delete` | Delete an aquarium, using `id` |
| `POST` | `/instant_feed` | Feed now, with `request` set to `feed` |
| `POST` | `/set_feeding_times` | Add feeding times, as JSON: `{"data": ["Morning at 8:30"]}` |
| `POST` | `/remove_time` | Remove a feeding time, using its text as `request` |
| `POST` | `/clear_log` | Clear a log, with `request` set to `log_clear_stat` or `log_clear_feed` |

Apart from `/set_feeding_times`, `POST` requests use form data.

## Limitations

- There is no login and the server runs in debug mode, so only use it on a trusted home network.
- Scheduled feeding times are kept in memory and are lost when the server restarts.
- Feeding waits until the camera detects at least one fish.
- Sensor readings take several seconds because the serial connection is reopened each time.
