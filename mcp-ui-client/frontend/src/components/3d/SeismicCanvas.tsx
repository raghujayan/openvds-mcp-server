import React, { Suspense, useMemo } from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Html, PerspectiveCamera } from '@react-three/drei';
import { SeismicSlice } from './SeismicSlice';

export interface SliceData {
  id: string;
  imageUrl: string;
  position: [number, number, number];
  rotation: [number, number, number];
  dimensions: [number, number];
  sliceType?: 'inline' | 'crossline' | 'time';
  sliceValue?: number;
}

interface SeismicCanvasProps {
  slices: SliceData[];
  surveyBounds?: [number, number, number];
}

/**
 * SeismicCanvas - 3D visualization of seismic slices
 * 
 * FIXED: Uses uniform 100x100 dimensions for all slices to prevent squishing.
 * The texture will stretch to fit the plane, which is standard for seismic viz.
 */
export const SeismicCanvas: React.FC<SeismicCanvasProps> = ({ slices, surveyBounds = [1000, 800, 1000] }) => {
  console.log('[SeismicCanvas] Rendering with', slices.length, 'slices');
  
  // Scale factor for positions (seismic coords can be huge 10000+)
  const SCALE_FACTOR = 0.1;
  
  // FIXED: Uniform cube size for all slices - prevents squishing/distortion
  const CUBE_SIZE = 100;
  
  const normalizedSlices = useMemo(() => {
    // Filter out slices without sliceType
    const validSlices = slices.filter(slice => {
      if (!slice.sliceType) {
        console.warn('[SeismicCanvas] Filtering out slice ' + slice.id + ' - no sliceType');
        return false;
      }
      return true;
    });
    
    return validSlices.map(slice => {
      // Scale positions to fit within reasonable 3D space
      const scaledPosition: [number, number, number] = [
        slice.position[0] * SCALE_FACTOR,
        slice.position[1] * SCALE_FACTOR,
        slice.position[2] * SCALE_FACTOR
      ];
      
      // UNIFORM dimensions for ALL slices - prevents squishing/distortion
      // All slices are 100x100 regardless of input dimensions
      const uniformDimensions: [number, number] = [CUBE_SIZE, CUBE_SIZE];
      
      console.log('[SeismicCanvas] ' + slice.sliceType + ' slice: dims=' + uniformDimensions[0] + 'x' + uniformDimensions[1]);
      
      return {
        ...slice,
        position: scaledPosition,
        dimensions: uniformDimensions
      };
    });
  }, [slices]);

  // Calculate bounds based on actual slice positions
  const bounds = useMemo(() => {
    if (normalizedSlices.length === 0) return surveyBounds;
    
    let maxExtent = CUBE_SIZE;
    normalizedSlices.forEach(s => {
      maxExtent = Math.max(maxExtent, 
        Math.abs(s.position[0]) + s.dimensions[0]/2,
        Math.abs(s.position[1]) + s.dimensions[1]/2,
        Math.abs(s.position[2]) + s.dimensions[0]/2
      );
    });
    return [maxExtent * 2, maxExtent * 2, maxExtent * 2] as [number, number, number];
  }, [normalizedSlices, surveyBounds]);

  const cameraDistance = Math.max(...bounds) * 1.5;

  return (
    <div style={{ width: '100%', height: '100%', backgroundColor: '#1a1d21' }}>
      <Canvas>
        <PerspectiveCamera 
          makeDefault 
          position={[cameraDistance * 0.7, cameraDistance * 0.5, cameraDistance * 0.7]} 
          fov={50}
          near={0.1}
          far={cameraDistance * 10}
        />
        
        <ambientLight intensity={0.8} />
        <directionalLight position={[cameraDistance, cameraDistance, cameraDistance]} intensity={0.5} />
        
        <Suspense fallback={<Html center><div style={{color: 'white'}}>Loading 3D...</div></Html>}>
          <group>
            {/* Render Slices */}
            {normalizedSlices.map((slice) => (
              <SeismicSlice
                key={slice.id + '-' + slice.dimensions[0] + '-' + slice.dimensions[1]}
                imageUrl={slice.imageUrl}
                position={slice.position}
                rotation={slice.rotation}
                dimensions={slice.dimensions}
                sliceType={slice.sliceType}
              />
            ))}

            {/* Grid on the floor */}
            <gridHelper 
              args={[bounds[0], 20, '#666', '#444']} 
              position={[0, -bounds[1]/2, 0]} 
            />
            
            {/* Axes helper */}
            <axesHelper args={[bounds[0] * 0.3]} />
            
            {/* Bounding Box Wireframe */}
            <mesh position={[0, 0, 0]}>
              <boxGeometry args={bounds} />
              <meshBasicMaterial wireframe color="#555" transparent opacity={0.2} />
            </mesh>
          </group>
          
          <OrbitControls 
            makeDefault 
            enableDamping
            dampingFactor={0.05}
            minDistance={10}
            maxDistance={cameraDistance * 5}
          />
        </Suspense>
      </Canvas>
    </div>
  );
};
