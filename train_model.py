import numpy as np
import pandas as pd
import os
import matplotlib.pyplot as plt
import seaborn as sns
import cv2
import tensorflow as tf
from tensorflow.keras.applications import ResNet50
from tensorflow.keras.models import Model
from tensorflow.keras.layers import Dense, GlobalAveragePooling2D, Dropout, BatchNormalization
from tensorflow.keras.optimizers import Adam
from tensorflow.keras.preprocessing.image import ImageDataGenerator
from tensorflow.keras.callbacks import ReduceLROnPlateau, EarlyStopping, ModelCheckpoint
from sklearn.utils.class_weight import compute_class_weight
from sklearn.model_selection import train_test_split
from sklearn.metrics import confusion_matrix, classification_report

# Constants
IMG_SIZE = 224
BATCH_SIZE = 32
EPOCHS = 100  # Increased epochs
LEARNING_RATE = 1e-4
VALIDATION_SPLIT = 0.15
TEST_SPLIT = 0.15

# Data directories
TRAIN_DIR = "Cropped_train"
TEST_DIR = "Cropped_test"
CATEGORIES = ["glioma_tumor", "meningioma_tumor", "no_tumor", "pituitary_tumor"]

def print_dataset_info():
    """Print information about the dataset"""
    print("\nDataset Information:")
    for category in CATEGORIES:
        train_path = os.path.join(TRAIN_DIR, category)
        test_path = os.path.join(TEST_DIR, category)
        
        train_count = len(os.listdir(train_path)) if os.path.exists(train_path) else 0
        test_count = len(os.listdir(test_path)) if os.path.exists(test_path) else 0
        
        print(f"{category}:")
        print(f"  Training images: {train_count}")
        print(f"  Testing images: {test_count}")
        print()

def get_class_weights():
    """Compute class weights to handle imbalance"""
    # Count images in each class
    class_counts = []
    for category in CATEGORIES:
        train_path = os.path.join(TRAIN_DIR, category)
        count = len(os.listdir(train_path)) if os.path.exists(train_path) else 0
        class_counts.append(count)
    
    # Compute class weights
    class_weights = compute_class_weight(
        class_weight='balanced',
        classes=np.unique(CATEGORIES),
        y=np.repeat(CATEGORIES, class_counts)
    )
    
    # Create weight dictionary
    weight_dict = dict(zip(range(len(CATEGORIES)), class_weights))
    
    # Increase weight for no_tumor class to improve precision
    no_tumor_idx = CATEGORIES.index('no_tumor')
    weight_dict[no_tumor_idx] *= 2.0  # Increased weight for no_tumor class
    
    return weight_dict

def create_data_generators():
    """Create data generators with enhanced augmentation"""
    train_datagen = ImageDataGenerator(
        rescale=1./255,
        rotation_range=20,
        width_shift_range=0.2,
        height_shift_range=0.2,
        shear_range=0.2,
        zoom_range=0.2,
        horizontal_flip=True,
        vertical_flip=True,
        fill_mode='nearest',
        validation_split=VALIDATION_SPLIT
    )
    
    test_datagen = ImageDataGenerator(rescale=1./255)
    
    # Create generators with stratified split
    train_generator = train_datagen.flow_from_directory(
        TRAIN_DIR,
        target_size=(IMG_SIZE, IMG_SIZE),
        batch_size=BATCH_SIZE,
        class_mode='categorical',
        subset='training',
        shuffle=True
    )
    
    validation_generator = train_datagen.flow_from_directory(
        TRAIN_DIR,
        target_size=(IMG_SIZE, IMG_SIZE),
        batch_size=BATCH_SIZE,
        class_mode='categorical',
        subset='validation',
        shuffle=False
    )
    
    test_generator = test_datagen.flow_from_directory(
        TEST_DIR,
        target_size=(IMG_SIZE, IMG_SIZE),
        batch_size=BATCH_SIZE,
        class_mode='categorical',
        shuffle=False
    )
    
    print("\nClass mapping:", train_generator.class_indices)
    return train_generator, validation_generator, test_generator

def create_resnet50_model():
    """Create and compile enhanced ResNet50 model"""
    base_model = ResNet50(
        weights='imagenet',
        include_top=False,
        input_shape=(IMG_SIZE, IMG_SIZE, 3)
    )
    
    # Freeze early layers
    for layer in base_model.layers[:-30]:
        layer.trainable = False
    
    x = base_model.output
    x = GlobalAveragePooling2D()(x)
    
    # Enhanced architecture
    x = Dense(2048, activation='relu')(x)
    x = BatchNormalization()(x)
    x = Dropout(0.5)(x)
    
    x = Dense(1024, activation='relu')(x)
    x = BatchNormalization()(x)
    x = Dropout(0.5)(x)
    
    x = Dense(512, activation='relu')(x)
    x = BatchNormalization()(x)
    x = Dropout(0.3)(x)
    
    predictions = Dense(len(CATEGORIES), activation='softmax')(x)
    
    model = Model(inputs=base_model.input, outputs=predictions)
    
    optimizer = Adam(learning_rate=LEARNING_RATE)
    
    model.compile(
        optimizer=optimizer,
        loss='categorical_crossentropy',
        metrics=['accuracy']
    )
    
    return model

def plot_confusion_matrix(y_true, y_pred, classes):
    """Plot confusion matrix"""
    cm = confusion_matrix(y_true, y_pred)
    plt.figure(figsize=(10, 8))
    sns.heatmap(cm, annot=True, fmt='d', cmap='Blues',
                xticklabels=classes, yticklabels=classes)
    plt.title('Confusion Matrix')
    plt.ylabel('True Label')
    plt.xlabel('Predicted Label')
    plt.tight_layout()
    plt.savefig('confusion_matrix.png')
    plt.close()

def train_model():
    """Train the model with enhanced parameters"""
    print_dataset_info()
    
    # Get class weights
    class_weights = get_class_weights()
    print("\nClass weights:", class_weights)
    
    # Create data generators
    train_generator, validation_generator, test_generator = create_data_generators()
    
    # Create and compile model
    model = create_resnet50_model()
    
    # Enhanced callbacks
    reduce_lr = ReduceLROnPlateau(
        monitor='val_accuracy',
        factor=0.2,
        patience=5,
        min_lr=1e-6,
        verbose=1
    )
    
    early_stopping = EarlyStopping(
        monitor='val_accuracy',
        patience=10,
        restore_best_weights=True,
        verbose=1
    )
    
    checkpoint = ModelCheckpoint(
        'best_model.h5',
        monitor='val_accuracy',
        save_best_only=True,
        mode='max',
        verbose=1
    )
    
    # Train the model
    history = model.fit(
        train_generator,
        steps_per_epoch=train_generator.samples // BATCH_SIZE,
        epochs=EPOCHS,
        validation_data=validation_generator,
        validation_steps=validation_generator.samples // BATCH_SIZE,
        callbacks=[reduce_lr, early_stopping, checkpoint],
        class_weight=class_weights
    )
    
    # Evaluate on test set
    test_loss, test_accuracy = model.evaluate(test_generator)
    print(f"\nTest accuracy: {test_accuracy:.4f}")
    
    # Get predictions for confusion matrix
    y_pred = model.predict(test_generator)
    y_pred_classes = np.argmax(y_pred, axis=1)
    y_true = test_generator.classes
    
    # Plot confusion matrix
    plot_confusion_matrix(y_true, y_pred_classes, CATEGORIES)
    
    # Print classification report
    print("\nClassification Report:")
    print(classification_report(y_true, y_pred_classes, target_names=CATEGORIES))
    
    # Plot training history
    plt.figure(figsize=(12, 4))
    
    plt.subplot(1, 2, 1)
    plt.plot(history.history['accuracy'])
    plt.plot(history.history['val_accuracy'])
    plt.title('Model Accuracy')
    plt.ylabel('Accuracy')
    plt.xlabel('Epoch')
    plt.legend(['Train', 'Validation'], loc='upper left')
    
    plt.subplot(1, 2, 2)
    plt.plot(history.history['loss'])
    plt.plot(history.history['val_loss'])
    plt.title('Model Loss')
    plt.ylabel('Loss')
    plt.xlabel('Epoch')
    plt.legend(['Train', 'Validation'], loc='upper left')
    
    plt.tight_layout()
    plt.savefig('training_history.png')
    plt.close()
    
    # Save the final model
    model.save('brain_tumor_classifier.h5')

if __name__ == "__main__":
    print("Starting model training...")
    train_model()
    print("Training completed! Model saved as 'brain_tumor_classifier.h5'") 